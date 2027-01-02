#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Wave 7 P1 GPU/NativeImage/DirectBuf
leaks (L-15..L-20, L-28, L-29, L-32) and JourneyMap Render-thread CNFE storm (C5).

Targets (13 classes across 6 mod JARs — zero overlap with peers & W4/W5/W6):
  1. AE2-Suite-26.4.jar (L-15, L-32):
     - com/glodblock/github/ae2netanalyser/client/render/NetworkRender
     - com/glodblock/github/ae2netanalyser/client/render/ProfileRender
       * Wrap createVBO() in try/finally ByteBufferBuilder.close() (fixes off-heap leak).
       * Add oalgo$onDisconnect() nulling currentAnalyser/currentProfiler, clear on null
         player in hook(), and register ClientPlayerNetworkEvent.LoggingOut listener.
  2. AlexsCaves-Suite-26.4.jar (L-16, L-29):
     - com/github/alexmodguy/alexscaves/client/render/misc/CaveMapRenderer
       * Access-ordered LRU-64 for CAVE_MAPS_ITEM_FRAME & CAVE_MAPS_HAND with monotonic
         texture ID counter (prevents textureLocation collisions after eviction), releasing
         TextureManager provider + closing TextureResources on eviction & disconnect.
     - com/github/alexthe666/citadel/client/texture/CitadelTextureManager
       * Bounded LRU-32 for VIDEO_TEXTURES + oalgo$clearVideoTextures() releasing from
         TextureManager & closing VideoFrameTexture (GPU + NativeImage) on disconnect/reload.
     - com/github/alexmodguy/alexscaves/client/render/blockentity/HologramProjectorBlockRenderer
       * Synchronized access-ordered LRU-256 for playerInfoMap (null-value safe) + clear
         on disconnect.
  3. TechPower-Suite-26.4.jar (L-17):
     - committee/nova/mods/avaritia/api/client/util/TextureUtils
       * Synchronized access-ordered LRU-64 for CACHE (closing evicted/replaced NativeImage)
         and BUFFER_CACHE + oalgo$clearCaches() on disconnect & resource reload.
  4. ETF-EMF-Suite-26.4.jar (L-18):
     - traben/entity_texture_features/utils/ETFUtils2
       * Add oalgo$clearRegisteredImages() closing & clearing REGISTERED_IMAGES under
         synchronized(REGISTERED_IMAGES), and synchronize copy/put accesses to prevent UAF.
     - traben/entity_texture_features/features/ETFManager
       * Invoke ETFUtils2.oalgo$clearRegisteredImages() inside oalgo$resetInstanceImpl()
         (executed by ETFManager.resetInstance()).
  5. IronsSpellbooks-Suite-26.4.jar (L-19, L-28):
     - io/redspace/ironslib/statue/client/StatueTextureManager
       * Preserve ConcurrentHashMap TEXTURES; track TextureResources in LRU-128, releasing
         TextureManager provider & closing evicted TextureResources + closing uploaded
         NativeImage after upload + oalgo$clearTextures() on disconnect.
     - io/redspace/ironsspellbooks/player/ClientMagicData
       * Add oalgo$clearSyncedData() clearing playerSyncedDataLookup on LoggingOut, client
         LevelEvent.Unload, and WeakReference-tracked level change (+ cap at 512 entries).
  6. journeymap-neoforge-26.4-6.0.12.jar (L-20, C5):
     - journeymap/client/texture/IgnSkin
       * Synchronized access-ordered LRU-256 for faceImageCache & nativeImageCache; transfer
         NativeImage ownership via nativeImageCache.remove(uuid) in getFace() (no double-close
         or UAF); release journeymap:skin/<uuid> & close evicted/cleared textures on disconnect.
     - journeymap/common/chunk/JMChunkFile
       * Replace unbounded per-thread LOCAL_DEFLATER/LOCAL_INFLATER usage with bounded
         ArrayBlockingQueue(4) pools calling .end() on surplus and draining via common
         LevelEvent.Unload (dedicated-server safe).
     - journeymap/common/util/ReflectionHelper
       * Cache positive & negative (Void.TYPE sentinel) Class.forName lookups in bounded
         ConcurrentHashMap (cap 4096) in isInstanceOf & getClasses (eliminates 545 CNFE/136s
         on Render thread for software.bernie.geckolib.renderer.GeoEntityRenderer -> 0/s).

Uses OW2 ASM 9.x (ClassReader flags 0 — never EXPAND_FRAMES; ClassWriter COMPUTE_MAXS —
never COMPUTE_FRAMES; verified with CheckClassAdapter, BasicVerifier, duplicate-member
check, and major version <= 69).

Usage:
  python port/tools/patch_gpu_native_leaks_26_4.py --check --mods <mods_dir> [--asm-dir DIR]
  python port/tools/patch_gpu_native_leaks_26_4.py --apply --mods <mods_dir> [--asm-dir DIR]
  python port/tools/patch_gpu_native_leaks_26_4.py --check <jar_or_mods_dir ...> [--asm-dir DIR]
  python port/tools/patch_gpu_native_leaks_26_4.py --apply <jar_or_mods_dir ...> [--asm-dir DIR]

Exit codes:
  --check: 0 all targeted jars patched, 1 one or more pending, 2 error / mismatch
  --apply: 0 patched or already patched, 2 error / mismatch
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
import zlib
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

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAR_TARGETS: dict[str, tuple[tuple[str, str], ...]] = {
    "AE2-Suite-26.4.jar": (
        ("ae2_net", "com/glodblock/github/ae2netanalyser/client/render/NetworkRender.class"),
        ("ae2_prof", "com/glodblock/github/ae2netanalyser/client/render/ProfileRender.class"),
    ),
    "AlexsCaves-Suite-26.4.jar": (
        ("ac_cavemap", "com/github/alexmodguy/alexscaves/client/render/misc/CaveMapRenderer.class"),
        ("ac_citadel", "com/github/alexthe666/citadel/client/texture/CitadelTextureManager.class"),
        ("ac_holo", "com/github/alexmodguy/alexscaves/client/render/blockentity/HologramProjectorBlockRenderer.class"),
    ),
    "TechPower-Suite-26.4.jar": (
        ("tp_avaritia", "committee/nova/mods/avaritia/api/client/util/TextureUtils.class"),
    ),
    "ETF-EMF-Suite-26.4.jar": (
        ("etf_utils2", "traben/entity_texture_features/utils/ETFUtils2.class"),
        ("etf_mgr", "traben/entity_texture_features/features/ETFManager.class"),
    ),
    "IronsSpellbooks-Suite-26.4.jar": (
        ("iss_statue", "io/redspace/ironslib/statue/client/StatueTextureManager.class"),
        ("iss_magic", "io/redspace/ironsspellbooks/player/ClientMagicData.class"),
    ),
    "journeymap-neoforge-26.4-6.0.12.jar": (
        ("jm_ignskin", "journeymap/client/texture/IgnSkin.class"),
        ("jm_chunkfile", "journeymap/common/chunk/JMChunkFile.class"),
        ("jm_reflect", "journeymap/common/util/ReflectionHelper.class"),
    ),
}

JAVA_PATCHER = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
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
import org.objectweb.asm.tree.IincInsnNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.InvokeDynamicInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.AnalyzerException;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchGpuNativeLeaks264 implements Opcodes {
    private static final String MARKER = "oalgo$gpuLeakFixV1";
    private static final int MAX_MAJOR = 69;

    // Common internal names
    private static final String OBJ = "java/lang/Object";
    private static final String STR = "java/lang/String";
    private static final String CLS = "java/lang/Class";
    private static final String THROWABLE = "java/lang/Throwable";
    private static final String MAP = "java/util/Map";
    private static final String MAP_ENTRY = "java/util/Map$Entry";
    private static final String HMAP = "java/util/HashMap";
    private static final String LHMAP = "java/util/LinkedHashMap";
    private static final String CHM = "java/util/concurrent/ConcurrentHashMap";
    private static final String ABQ = "java/util/concurrent/ArrayBlockingQueue";
    private static final String COLLECTIONS = "java/util/Collections";
    private static final String SET = "java/util/Set";
    private static final String ITER = "java/util/Iterator";
    private static final String UUID = "java/util/UUID";
    private static final String ATOMIC_INT = "java/util/concurrent/atomic/AtomicInteger";
    private static final String WEAK_REF = "java/lang/ref/WeakReference";
    private static final String DEFLATER = "java/util/zip/Deflater";
    private static final String INFLATER = "java/util/zip/Inflater";
    private static final String DEF_OUT = "java/util/zip/DeflaterOutputStream";
    private static final String INF_IN = "java/util/zip/InflaterInputStream";
    private static final String BAOS = "java/io/ByteArrayOutputStream";
    private static final String BAIS = "java/io/ByteArrayInputStream";
    private static final String BYTE_BUF = "java/nio/ByteBuffer";

    private static final String MC = "net/minecraft/client/Minecraft";
    private static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    private static final String TEX_MGR = "net/minecraft/client/renderer/texture/TextureManager";
    private static final String TEX_RES = "net/minecraft/client/renderer/texture/TextureResources";
    private static final String NATIVE_IMG = "com/mojang/blaze3d/platform/NativeImage";
    private static final String BBB = "com/mojang/blaze3d/vertex/ByteBufferBuilder";
    private static final String RES_MGR = "net/minecraft/server/packs/resources/ResourceManager";
    private static final String RELOADABLE_RM = "net/minecraft/server/packs/resources/ReloadableResourceManager";
    private static final String RM_RELOAD_LISTENER = "net/minecraft/server/packs/resources/ResourceManagerReloadListener";

    private static final String NEOFORGE = "net/neoforged/neoforge/common/NeoForge";
    private static final String EVENT_BUS = "net/neoforged/bus/api/IEventBus";
    private static final String LOGGING_OUT = "net/neoforged/neoforge/client/event/ClientPlayerNetworkEvent$LoggingOut";
    private static final String LEVEL_UNLOAD = "net/neoforged/neoforge/event/level/LevelEvent$Unload";
    private static final String LEVEL_ACCESSOR = "net/minecraft/world/level/LevelAccessor";

    private static final String AE2_NET = "com/glodblock/github/ae2netanalyser/client/render/NetworkRender";
    private static final String AE2_PROF = "com/glodblock/github/ae2netanalyser/client/render/ProfileRender";
    private static final String AC_CAVEMAP = "com/github/alexmodguy/alexscaves/client/render/misc/CaveMapRenderer";
    private static final String AC_CITADEL = "com/github/alexthe666/citadel/client/texture/CitadelTextureManager";
    private static final String AC_VFT = "com/github/alexthe666/citadel/client/texture/VideoFrameTexture";
    private static final String AC_HOLO = "com/github/alexmodguy/alexscaves/client/render/blockentity/HologramProjectorBlockRenderer";
    private static final String TP_TEXUTILS = "committee/nova/mods/avaritia/api/client/util/TextureUtils";
    private static final String ETF_UTILS2 = "traben/entity_texture_features/utils/ETFUtils2";
    private static final String ETF_MGR = "traben/entity_texture_features/features/ETFManager";
    private static final String ISS_STATUE = "io/redspace/ironslib/statue/client/StatueTextureManager";
    private static final String ISS_MAGIC = "io/redspace/ironsspellbooks/player/ClientMagicData";
    private static final String JM_IGNSKIN = "journeymap/client/texture/IgnSkin";
    private static final String JM_DYN_TEX = "journeymap/client/texture/JmDynamicTexture";
    private static final String JM_CHUNK = "journeymap/common/chunk/JMChunkFile";
    private static final String JM_REFLECT = "journeymap/common/util/ReflectionHelper";

    private static final Handle LMF_HANDLE = new Handle(
        H_INVOKESTATIC,
        "java/lang/invoke/LambdaMetafactory",
        "metafactory",
        "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
            + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
            + "Ljava/lang/invoke/CallSite;",
        false
    );

    // =========================================================================
    // Generic ASM Utilities
    // =========================================================================

    private static FrameNode ffull(Object[] locals, Object... stack) {
        return new FrameNode(F_FULL, locals.length, locals, stack.length, stack);
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) return true;
        }
        return false;
    }

    private static FieldNode requireField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) return f;
        }
        throw new IllegalStateException("Missing field " + cn.name + "." + name);
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        return null;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        MethodNode m = findMethod(cn, name, desc);
        if (m == null) {
            throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
        }
        return m;
    }

    private static void addMarker(ClassNode cn) {
        if (!hasField(cn, MARKER)) {
            cn.fields.add(new FieldNode(
                ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
                MARKER, "Z", null, Boolean.TRUE
            ));
        }
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getPrevious();
        return n;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    private static InsnNode requireLastReturn(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == RETURN) return (InsnNode) n;
        }
        throw new IllegalStateException("Missing RETURN in " + mn.name + mn.desc);
    }

    private static MethodNode ensureClinit(ClassNode cn) {
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        if (cl == null) {
            cl = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
            cl.instructions.add(new InsnNode(RETURN));
            cn.methods.add(cl);
        }
        return cl;
    }

    private static void addIntConst(InsnList il, int v) {
        if (v >= -1 && v <= 5) {
            il.add(new InsnNode(ICONST_0 + v));
        } else if (v >= Byte.MIN_VALUE && v <= Byte.MAX_VALUE) {
            il.add(new IntInsnNode(BIPUSH, v));
        } else if (v >= Short.MIN_VALUE && v <= Short.MAX_VALUE) {
            il.add(new IntInsnNode(SIPUSH, v));
        } else {
            il.add(new LdcInsnNode(v));
        }
    }

    private static InvokeDynamicInsnNode consumerLambda(String owner, String implName, String eventInternal) {
        String implDesc = "(L" + eventInternal + ";)V";
        return new InvokeDynamicInsnNode(
            "accept",
            "()Ljava/util/function/Consumer;",
            LMF_HANDLE,
            Type.getMethodType("(Ljava/lang/Object;)V"),
            new Handle(H_INVOKESTATIC, owner, implName, implDesc, false),
            Type.getMethodType(implDesc)
        );
    }

    private static InvokeDynamicInsnNode runnableLambda(String owner, String implName) {
        return new InvokeDynamicInsnNode(
            "run",
            "()Ljava/lang/Runnable;",
            LMF_HANDLE,
            Type.getMethodType("()V"),
            new Handle(H_INVOKESTATIC, owner, implName, "()V", false),
            Type.getMethodType("()V")
        );
    }

    private static InvokeDynamicInsnNode reloadListenerLambda(String owner, String implName) {
        String desc = "(L" + RES_MGR + ";)V";
        return new InvokeDynamicInsnNode(
            "onResourceManagerReload",
            "()L" + RM_RELOAD_LISTENER + ";",
            LMF_HANDLE,
            Type.getMethodType(desc),
            new Handle(H_INVOKESTATIC, owner, implName, desc, false),
            Type.getMethodType(desc)
        );
    }

    /** Emit `private static Map oalgo$newLruMap()` -> Collections.synchronizedMap(new LinkedHashMap(16, 0.75f, true)). */
    private static void addNewLruMapHelper(ClassNode cn) {
        MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$newLruMap", "()Ljava/util/Map;", null, null);
        InsnList il = m.instructions;
        il.add(new TypeInsnNode(NEW, LHMAP));
        il.add(new InsnNode(DUP));
        il.add(new IntInsnNode(BIPUSH, 16));
        il.add(new LdcInsnNode(0.75f));
        il.add(new InsnNode(ICONST_1));
        il.add(new MethodInsnNode(INVOKESPECIAL, LHMAP, "<init>", "(IFZ)V", false));
        il.add(new MethodInsnNode(INVOKESTATIC, COLLECTIONS, "synchronizedMap", "(Ljava/util/Map;)Ljava/util/Map;", false));
        il.add(new InsnNode(ARETURN));
        cn.methods.add(m);
    }

    /** Replace `new <mapImpl>(); putstatic field` in <clinit> with `invokestatic oalgo$newLruMap(); putstatic field`. */
    private static void replaceStaticMapInitWithLru(ClassNode cn, MethodNode clinit, String fieldName, String expectedImpl) {
        int replaced = 0;
        for (AbstractInsnNode n : clinit.instructions.toArray()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == PUTSTATIC
                    && cn.name.equals(fi.owner) && fieldName.equals(fi.name)) {
                AbstractInsnNode init = prevReal(fi.getPrevious());
                AbstractInsnNode dup = init != null ? prevReal(init.getPrevious()) : null;
                AbstractInsnNode nw = dup != null ? prevReal(dup.getPrevious()) : null;
                if (init instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESPECIAL
                        && expectedImpl.equals(mi.owner) && "<init>".equals(mi.name) && "()V".equals(mi.desc)
                        && dup != null && dup.getOpcode() == DUP
                        && nw instanceof TypeInsnNode ti && ti.getOpcode() == NEW && expectedImpl.equals(ti.desc)) {
                    clinit.instructions.insertBefore(nw, new MethodInsnNode(
                        INVOKESTATIC, cn.name, "oalgo$newLruMap", "()Ljava/util/Map;", false));
                    clinit.instructions.remove(nw);
                    clinit.instructions.remove(dup);
                    clinit.instructions.remove(init);
                    replaced++;
                }
            }
        }
        if (replaced != 1) {
            throw new IllegalStateException("Expected 1 new " + expectedImpl + "() init for "
                + cn.name + "." + fieldName + ", got " + replaced);
        }
    }

    /** Add LoggingOut listener registration helper (client-side, try/catch Throwable safe). */
    private static void addLoggingOutHook(ClassNode cn, String clearMethodName, boolean alsoReloadListener) {
        // private static void oalgo$onLoggingOut(LoggingOut e) { clearMethodName(); }
        MethodNode onOut = new MethodNode(
            ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
            "oalgo$onLoggingOut",
            "(L" + LOGGING_OUT + ";)V",
            null,
            null
        );
        onOut.instructions.add(new MethodInsnNode(INVOKESTATIC, cn.name, clearMethodName, "()V", false));
        onOut.instructions.add(new InsnNode(RETURN));
        cn.methods.add(onOut);

        if (alsoReloadListener) {
            // private static void oalgo$onResourceReload(ResourceManager rm) { clearMethodName(); }
            MethodNode onReload = new MethodNode(
                ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$onResourceReload",
                "(L" + RES_MGR + ";)V",
                null,
                null
            );
            onReload.instructions.add(new MethodInsnNode(INVOKESTATIC, cn.name, clearMethodName, "()V", false));
            onReload.instructions.add(new InsnNode(RETURN));
            cn.methods.add(onReload);

            // private static void oalgo$registerReloadListener()
            MethodNode regReload = new MethodNode(
                ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$registerReloadListener",
                "()V",
                null,
                null
            );
            InsnList rl = regReload.instructions;
            LabelNode lTryS = new LabelNode(), lTryE = new LabelNode(), lCatch = new LabelNode(), lEnd = new LabelNode();
            rl.add(lTryS);
            rl.add(new MethodInsnNode(INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
            rl.add(new VarInsnNode(ASTORE, 0));
            rl.add(new VarInsnNode(ALOAD, 0));
            rl.add(new JumpInsnNode(IFNULL, lTryE));
            rl.add(new VarInsnNode(ALOAD, 0));
            rl.add(new MethodInsnNode(INVOKEVIRTUAL, MC, "getResourceManager", "()L" + RES_MGR + ";", false));
            rl.add(new VarInsnNode(ASTORE, 1));
            rl.add(new VarInsnNode(ALOAD, 1));
            rl.add(new TypeInsnNode(INSTANCEOF, RELOADABLE_RM));
            rl.add(new JumpInsnNode(IFEQ, lTryE));
            rl.add(new VarInsnNode(ALOAD, 1));
            rl.add(new TypeInsnNode(CHECKCAST, RELOADABLE_RM));
            rl.add(reloadListenerLambda(cn.name, "oalgo$onResourceReload"));
            rl.add(new MethodInsnNode(INVOKEVIRTUAL, RELOADABLE_RM, "registerReloadListener",
                "(Lnet/minecraft/server/packs/resources/PreparableReloadListener;)V", false));
            rl.add(lTryE);
            rl.add(ffull(new Object[]{}));
            rl.add(new JumpInsnNode(GOTO, lEnd));
            rl.add(lCatch);
            rl.add(ffull(new Object[]{}, THROWABLE));
            rl.add(new InsnNode(POP));
            rl.add(lEnd);
            rl.add(ffull(new Object[]{}));
            rl.add(new InsnNode(RETURN));
            regReload.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, THROWABLE));
            cn.methods.add(regReload);
        }

        // private static void oalgo$registerLifecycleHooks()
        MethodNode reg = new MethodNode(
            ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
            "oalgo$registerLifecycleHooks",
            "()V",
            null,
            null
        );
        InsnList il = reg.instructions;
        LabelNode lTry1S = new LabelNode(), lTry1E = new LabelNode(), lCatch1 = new LabelNode(), lAfter1 = new LabelNode();
        il.add(lTry1S);
        il.add(new FieldInsnNode(GETSTATIC, NEOFORGE, "EVENT_BUS", "L" + EVENT_BUS + ";"));
        il.add(new VarInsnNode(ASTORE, 0));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNULL, lTry1E));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new LdcInsnNode(Type.getObjectType(LOGGING_OUT)));
        il.add(consumerLambda(cn.name, "oalgo$onLoggingOut", LOGGING_OUT));
        il.add(new MethodInsnNode(INVOKEINTERFACE, EVENT_BUS, "addListener",
            "(Ljava/lang/Class;Ljava/util/function/Consumer;)V", true));
        il.add(lTry1E);
        il.add(ffull(new Object[]{}));
        il.add(new JumpInsnNode(GOTO, lAfter1));
        il.add(lCatch1);
        il.add(ffull(new Object[]{}, THROWABLE));
        il.add(new InsnNode(POP));
        il.add(lAfter1);
        il.add(ffull(new Object[]{}));
        reg.tryCatchBlocks.add(new TryCatchBlockNode(lTry1S, lTry1E, lCatch1, THROWABLE));

        if (alsoReloadListener) {
            LabelNode lTry2S = new LabelNode(), lTry2E = new LabelNode(), lCatch2 = new LabelNode(), lAfter2 = new LabelNode();
            il.add(lTry2S);
            il.add(new MethodInsnNode(INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
            il.add(new VarInsnNode(ASTORE, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lTry2E));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(runnableLambda(cn.name, "oalgo$registerReloadListener"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, MC, "execute", "(Ljava/lang/Runnable;)V", false));
            il.add(lTry2E);
            il.add(ffull(new Object[]{}));
            il.add(new JumpInsnNode(GOTO, lAfter2));
            il.add(lCatch2);
            il.add(ffull(new Object[]{}, THROWABLE));
            il.add(new InsnNode(POP));
            il.add(lAfter2);
            il.add(ffull(new Object[]{}));
            reg.tryCatchBlocks.add(new TryCatchBlockNode(lTry2S, lTry2E, lCatch2, THROWABLE));
        }

        il.add(new InsnNode(RETURN));
        cn.methods.add(reg);
    }

    /** Emit `Minecraft.getInstance().getTextureManager().release(id)` safely inside try/catch Throwable. */
    private static void emitSafeTextureRelease(
            InsnList il, List<TryCatchBlockNode> tcbs, int idSlot, Object[] baseLocals, LabelNode externalEnd) {
        LabelNode lTryS = new LabelNode(), lTryE = new LabelNode(), lCatch = new LabelNode();
        LabelNode lEnd = externalEnd != null ? externalEnd : new LabelNode();
        il.add(new VarInsnNode(ALOAD, idSlot));
        il.add(new JumpInsnNode(IFNULL, lEnd));
        il.add(lTryS);
        il.add(new MethodInsnNode(INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
        il.add(new InsnNode(DUP));
        il.add(new JumpInsnNode(IFNULL, lTryE));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MC, "getTextureManager", "()L" + TEX_MGR + ";", false));
        il.add(new InsnNode(DUP));
        il.add(new JumpInsnNode(IFNULL, lTryE));
        il.add(new VarInsnNode(ALOAD, idSlot));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, TEX_MGR, "release", "(L" + IDENTIFIER + ";)V", false));
        il.add(new JumpInsnNode(GOTO, lEnd));
        il.add(lTryE);
        il.add(ffull(baseLocals, OBJ));
        il.add(new InsnNode(POP));
        il.add(new JumpInsnNode(GOTO, lEnd));
        il.add(lCatch);
        il.add(ffull(baseLocals, THROWABLE));
        il.add(new InsnNode(POP));
        if (externalEnd == null) {
            il.add(lEnd);
            il.add(ffull(baseLocals));
        }
        tcbs.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, THROWABLE));
    }

    /**
     * Build a static synchronized LRU put-and-evict helper:
     *   private static Object <name>(Map map, Object key, Object val)
     * Synchronizes on `map`, inserts (key, val), optionally calls `closeCallback(key, prev)` if replaced,
     * and evicts eldest entries while `map.size() > maxSize` calling `closeCallback(evKey, evVal)`.
     * If `closeCallback == null`, no close call is emitted (plain LRU cap).
     */
    private static MethodNode buildLruPutHelper(
            String owner, String helperName, int maxSize, String closeCallbackName, String closeCallbackDesc) {
        MethodNode m = new MethodNode(
            ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
            helperName,
            "(Ljava/util/Map;Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;",
            null,
            null
        );
        // locals: 0=map, 1=key, 2=val, 3=prev, 4=it, 5=entry, 6=evKey, 7=evVal, 8=ex
        InsnList il = m.instructions;
        LabelNode lTryS = new LabelNode(), lTryE = new LabelNode(), lCatch = new LabelNode(), lCatchE = new LabelNode();
        LabelNode lLoop = new LabelNode(), lLoopEnd = new LabelNode();
        Object[] locals4 = new Object[]{MAP, OBJ, OBJ, OBJ};

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(MONITORENTER));
        il.add(lTryS);
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new VarInsnNode(ASTORE, 3));

        if (closeCallbackName != null) {
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, lLoop));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IF_ACMPEQ, lLoop));
            if ("(Ljava/lang/Object;)V".equals(closeCallbackDesc)) {
                il.add(new VarInsnNode(ALOAD, 3));
            } else {
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new VarInsnNode(ALOAD, 3));
            }
            il.add(new MethodInsnNode(INVOKESTATIC, owner, closeCallbackName, closeCallbackDesc, false));
        }

        // while (map.size() > maxSize)
        il.add(lLoop);
        il.add(ffull(locals4));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "size", "()I", true));
        addIntConst(il, maxSize);
        il.add(new JumpInsnNode(IF_ICMPLE, lLoopEnd));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "entrySet", "()Ljava/util/Set;", true));
        il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lLoopEnd));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, MAP_ENTRY));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP_ENTRY, "getKey", "()Ljava/lang/Object;", true));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP_ENTRY, "getValue", "()Ljava/lang/Object;", true));
        il.add(new VarInsnNode(ASTORE, 7));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "remove", "()V", true));

        if (closeCallbackName != null) {
            LabelNode lSkipClose = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new JumpInsnNode(IFNULL, lSkipClose));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IF_ACMPEQ, lSkipClose));
            if ("(Ljava/lang/Object;)V".equals(closeCallbackDesc)) {
                il.add(new VarInsnNode(ALOAD, 7));
            } else {
                il.add(new VarInsnNode(ALOAD, 6));
                il.add(new VarInsnNode(ALOAD, 7));
            }
            il.add(new MethodInsnNode(INVOKESTATIC, owner, closeCallbackName, closeCallbackDesc, false));
            il.add(lSkipClose);
            il.add(ffull(new Object[]{MAP, OBJ, OBJ, OBJ, ITER, MAP_ENTRY, OBJ, OBJ}));
        }
        il.add(new JumpInsnNode(GOTO, lLoop));

        il.add(lLoopEnd);
        il.add(ffull(locals4));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(MONITOREXIT));
        il.add(lTryE);
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(ARETURN));

        il.add(lCatch);
        il.add(ffull(new Object[]{MAP, OBJ, OBJ}, THROWABLE));
        il.add(new VarInsnNode(ASTORE, 8));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(MONITOREXIT));
        il.add(lCatchE);
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new InsnNode(ATHROW));

        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, null));
        m.tryCatchBlocks.add(new TryCatchBlockNode(lCatch, lCatchE, lCatch, null));
        return m;
    }

    /** Build a static helper `private static void oalgo$closeMapEntries(Map map)` calling closeCallback on every entry & clearing. */
    private static MethodNode buildCloseMapHelper(
            String owner, String helperName, String closeCallbackName, String closeCallbackDesc) {
        MethodNode m = new MethodNode(
            ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
            helperName,
            "(Ljava/util/Map;)V",
            null,
            null
        );
        // locals: 0=map, 1=it, 2=entry, 3=k, 4=v, 5=ex
        InsnList il = m.instructions;
        LabelNode lTryS = new LabelNode(), lTryE = new LabelNode(), lCatch = new LabelNode(), lCatchE = new LabelNode();
        LabelNode lLoop = new LabelNode(), lLoopEnd = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(MONITORENTER));
        il.add(lTryS);
        if (closeCallbackName != null) {
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "entrySet", "()Ljava/util/Set;", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(lLoop);
            il.add(ffull(new Object[]{MAP, ITER}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lLoopEnd));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, MAP_ENTRY));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP_ENTRY, "getKey", "()Ljava/lang/Object;", true));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP_ENTRY, "getValue", "()Ljava/lang/Object;", true));
            il.add(new VarInsnNode(ASTORE, 4));
            if ("(Ljava/lang/Object;)V".equals(closeCallbackDesc)) {
                il.add(new VarInsnNode(ALOAD, 4));
            } else {
                il.add(new VarInsnNode(ALOAD, 3));
                il.add(new VarInsnNode(ALOAD, 4));
            }
            il.add(new MethodInsnNode(INVOKESTATIC, owner, closeCallbackName, closeCallbackDesc, false));
            il.add(new JumpInsnNode(GOTO, lLoop));
            il.add(lLoopEnd);
            il.add(ffull(new Object[]{MAP, ITER}));
        }
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "clear", "()V", true));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(MONITOREXIT));
        il.add(lTryE);
        il.add(new InsnNode(RETURN));

        il.add(lCatch);
        il.add(ffull(new Object[]{MAP}, THROWABLE));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(MONITOREXIT));
        il.add(lCatchE);
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new InsnNode(ATHROW));

        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, null));
        m.tryCatchBlocks.add(new TryCatchBlockNode(lCatch, lCatchE, lCatch, null));
        return m;
    }

    /** Emit `private static void oalgo$closeNativeImgObj(Object o)` closing NativeImage safely. */
    private static MethodNode buildCloseNativeImgObjHelper() {
        MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$closeNativeImgObj", "(Ljava/lang/Object;)V", null, null);
        InsnList il = m.instructions;
        LabelNode lTryS = new LabelNode(), lTryE = new LabelNode(), lCatch = new LabelNode(), lEnd = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new TypeInsnNode(INSTANCEOF, NATIVE_IMG));
        il.add(new JumpInsnNode(IFEQ, lEnd));
        il.add(lTryS);
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new TypeInsnNode(CHECKCAST, NATIVE_IMG));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, NATIVE_IMG, "close", "()V", false));
        il.add(lTryE);
        il.add(new JumpInsnNode(GOTO, lEnd));
        il.add(lCatch);
        il.add(ffull(new Object[]{OBJ}, THROWABLE));
        il.add(new InsnNode(POP));
        il.add(lEnd);
        il.add(ffull(new Object[]{OBJ}));
        il.add(new InsnNode(RETURN));
        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, THROWABLE));
        return m;
    }

    // =========================================================================
    // 1. AE2-Suite: NetworkRender & ProfileRender (L-15, L-32)
    // =========================================================================

    private static boolean patchAe2Render(ClassNode cn, String expectedOwner, String vboDesc, String stackField) {
        if (!expectedOwner.equals(cn.name)) {
            throw new IllegalStateException("Expected " + expectedOwner + ", got " + cn.name);
        }
        if (hasField(cn, MARKER)) {
            requireMethod(cn, "oalgo$onDisconnect", "()V");
            return false;
        }
        requireField(cn, stackField);
        MethodNode vbo = requireMethod(cn, "createVBO", vboDesc);
        MethodNode hook = requireMethod(cn, "hook",
            "(Lnet/neoforged/neoforge/client/event/RenderLevelStageEvent$AfterTranslucentParticles;)V");
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");

        // Locate `new ByteBufferBuilder; dup; sipush 12288; invokespecial ByteBufferBuilder.<init>(I)V`
        MethodInsnNode bbbInit = null;
        AbstractInsnNode bbbSize = null;
        AbstractInsnNode bbbDup = null;
        TypeInsnNode bbbNew = null;
        int bbbCount = 0;
        for (AbstractInsnNode n : vbo.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESPECIAL
                    && BBB.equals(mi.owner) && "<init>".equals(mi.name) && "(I)V".equals(mi.desc)) {
                AbstractInsnNode sz = prevReal(mi.getPrevious());
                AbstractInsnNode dp = sz != null ? prevReal(sz.getPrevious()) : null;
                AbstractInsnNode nw = dp != null ? prevReal(dp.getPrevious()) : null;
                if (sz instanceof IntInsnNode ii && ii.getOpcode() == SIPUSH && ii.operand == 12288
                        && dp != null && dp.getOpcode() == DUP
                        && nw instanceof TypeInsnNode ti && ti.getOpcode() == NEW && BBB.equals(ti.desc)) {
                    bbbInit = mi;
                    bbbSize = sz;
                    bbbDup = dp;
                    bbbNew = ti;
                    bbbCount++;
                }
            }
        }
        if (bbbCount != 1) {
            throw new IllegalStateException("Expected 1 anonymous ByteBufferBuilder(12288) in "
                + cn.name + ".createVBO, got " + bbbCount);
        }

        // Compute parameter slot for the added ByteBufferBuilder argument
        Type[] origArgs = Type.getArgumentTypes(vboDesc);
        int bbbSlot = 1; // slot 0 = this
        for (Type t : origArgs) bbbSlot += t.getSize();
        String implDesc = vboDesc.substring(0, vboDesc.length() - 2) + "L" + BBB + ";)V";

        // Shift all local var indices >= bbbSlot in original createVBO by +1, and insert BBB in F_FULL frames
        int origAcc = vbo.access;
        vbo.name = "oalgo$createVBOImpl";
        vbo.access = ACC_PRIVATE | ACC_SYNTHETIC;
        vbo.desc = implDesc;
        vbo.signature = null;
        vbo.localVariables = null;

        for (AbstractInsnNode n : vbo.instructions.toArray()) {
            if (n instanceof VarInsnNode vi && vi.var >= bbbSlot) {
                vi.var += 1;
            } else if (n instanceof IincInsnNode inc && inc.var >= bbbSlot) {
                inc.var += 1;
            } else if (n instanceof FrameNode fn && fn.type == F_FULL && fn.local != null) {
                List<Object> nl = new ArrayList<>(fn.local);
                if (bbbSlot <= nl.size()) {
                    nl.add(bbbSlot, BBB);
                }
                fn.local = nl;
            }
        }
        // Replace `new ByteBufferBuilder; dup; sipush 12288; invokespecial <init>` with `aload bbbSlot`
        vbo.instructions.insertBefore(bbbNew, new VarInsnNode(ALOAD, bbbSlot));
        vbo.instructions.remove(bbbNew);
        vbo.instructions.remove(bbbDup);
        vbo.instructions.remove(bbbSize);
        vbo.instructions.remove(bbbInit);

        // Create wrapper `public void createVBO(...)` with try/finally bbb.close()
        MethodNode wrapper = new MethodNode(origAcc, "createVBO", vboDesc, null, null);
        InsnList wil = wrapper.instructions;
        LabelNode lTryS = new LabelNode(), lTryE = new LabelNode(), lCatch = new LabelNode();
        int exSlot = bbbSlot + 1;
        Object[] catchLocals = new Object[origArgs.length + 2];
        catchLocals[0] = cn.name;
        for (int i = 0; i < origArgs.length; i++) {
            catchLocals[i + 1] = origArgs[i].getInternalName();
        }
        catchLocals[origArgs.length + 1] = BBB;

        wil.add(new TypeInsnNode(NEW, BBB));
        wil.add(new InsnNode(DUP));
        wil.add(new IntInsnNode(SIPUSH, 12288));
        wil.add(new MethodInsnNode(INVOKESPECIAL, BBB, "<init>", "(I)V", false));
        wil.add(new VarInsnNode(ASTORE, bbbSlot));
        wil.add(lTryS);
        wil.add(new VarInsnNode(ALOAD, 0));
        int slot = 1;
        for (Type t : origArgs) {
            wil.add(new VarInsnNode(t.getOpcode(ILOAD), slot));
            slot += t.getSize();
        }
        wil.add(new VarInsnNode(ALOAD, bbbSlot));
        wil.add(new MethodInsnNode(INVOKESPECIAL, cn.name, "oalgo$createVBOImpl", implDesc, false));
        wil.add(lTryE);
        wil.add(new VarInsnNode(ALOAD, bbbSlot));
        wil.add(new MethodInsnNode(INVOKEVIRTUAL, BBB, "close", "()V", false));
        wil.add(new InsnNode(RETURN));

        wil.add(lCatch);
        wil.add(ffull(catchLocals, THROWABLE));
        wil.add(new VarInsnNode(ASTORE, exSlot));
        wil.add(new VarInsnNode(ALOAD, bbbSlot));
        wil.add(new MethodInsnNode(INVOKEVIRTUAL, BBB, "close", "()V", false));
        wil.add(new VarInsnNode(ALOAD, exSlot));
        wil.add(new InsnNode(ATHROW));
        wrapper.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, null));
        cn.methods.add(wrapper);

        // Add `public static void oalgo$onDisconnect()` nulling currentAnalyser/currentProfiler
        MethodNode onDisc = new MethodNode(ACC_PUBLIC | ACC_STATIC, "oalgo$onDisconnect", "()V", null, null);
        onDisc.instructions.add(new InsnNode(ACONST_NULL));
        onDisc.instructions.add(new FieldInsnNode(PUTSTATIC, cn.name, stackField, "Lnet/minecraft/world/item/ItemStack;"));
        onDisc.instructions.add(new InsnNode(RETURN));
        cn.methods.add(onDisc);

        // Add `private static LocalPlayer oalgo$checkPlayer(LocalPlayer p)`
        // (calling this right before `ifnull` avoids inserting any branches/frames into hook()!)
        {
            String lp = "net/minecraft/client/player/LocalPlayer";
            MethodNode chk = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$checkPlayer", "(L" + lp + ";)L" + lp + ";", null, null);
            InsnList cil = chk.instructions;
            LabelNode lRet = new LabelNode();
            cil.add(new VarInsnNode(ALOAD, 0));
            cil.add(new JumpInsnNode(IFNONNULL, lRet));
            cil.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$onDisconnect", "()V", false));
            cil.add(lRet);
            cil.add(ffull(new Object[]{lp}));
            cil.add(new VarInsnNode(ALOAD, 0));
            cil.add(new InsnNode(ARETURN));
            cn.methods.add(chk);
        }

        // In hook(): right before `ifnull <L_ret>` (after `aload_1`), invoke `oalgo$checkPlayer(LocalPlayer)LocalPlayer`
        JumpInsnNode playerNullJump = null;
        for (AbstractInsnNode n = hook.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode ji && ji.getOpcode() == IFNULL) {
                AbstractInsnNode prev = prevReal(ji.getPrevious());
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 1) {
                    playerNullJump = ji;
                    break;
                }
            }
        }
        if (playerNullJump == null) {
            throw new IllegalStateException("Missing `aload_1; ifnull` anchor in " + cn.name + ".hook");
        }
        hook.instructions.insertBefore(playerNullJump, new MethodInsnNode(
            INVOKESTATIC, cn.name, "oalgo$checkPlayer",
            "(Lnet/minecraft/client/player/LocalPlayer;)Lnet/minecraft/client/player/LocalPlayer;", false));

        // Register LoggingOut hook in <clinit>
        addLoggingOutHook(cn, "oalgo$onDisconnect", false);
        clinit.instructions.insertBefore(
            requireLastReturn(clinit),
            new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$registerLifecycleHooks", "()V", false)
        );

        addMarker(cn);
        return true;
    }

    // =========================================================================
    // 2A. AlexsCaves: CaveMapRenderer (L-16)
    // =========================================================================

    private static boolean patchCaveMapRenderer(ClassNode cn) {
        if (!AC_CAVEMAP.equals(cn.name)) {
            throw new IllegalStateException("Expected " + AC_CAVEMAP + ", got " + cn.name);
        }
        if (hasField(cn, MARKER)) {
            requireMethod(cn, "oalgo$clearCaches", "()V");
            return false;
        }
        requireField(cn, "CAVE_MAPS_ITEM_FRAME");
        requireField(cn, "CAVE_MAPS_HAND");
        requireField(cn, "textureResources");
        requireField(cn, "textureLocation");
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        MethodNode getMapFor = requireMethod(cn, "getMapFor",
            "(Lnet/minecraft/world/item/ItemStack;Z)L" + AC_CAVEMAP + ";");

        // Add monotonic AtomicInteger texture ID counter (avoids textureLocation collision after LRU eviction!)
        cn.fields.add(new FieldNode(
            ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
            "oalgo$nextTexId", "L" + ATOMIC_INT + ";", null, null
        ));

        addNewLruMapHelper(cn);
        replaceStaticMapInitWithLru(cn, clinit, "CAVE_MAPS_ITEM_FRAME", HMAP);
        replaceStaticMapInitWithLru(cn, clinit, "CAVE_MAPS_HAND", HMAP);

        // private static int oalgo$nextTextureId()
        {
            MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$nextTextureId", "()I", null, null);
            m.instructions.add(new FieldInsnNode(GETSTATIC, AC_CAVEMAP, "oalgo$nextTexId", "L" + ATOMIC_INT + ";"));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_INT, "getAndIncrement", "()I", false));
            m.instructions.add(new InsnNode(IRETURN));
            cn.methods.add(m);
        }

        // private static void oalgo$closeEntry(Object obj)
        {
            MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$closeEntry", "(Ljava/lang/Object;)V", null, null);
            InsnList il = m.instructions;
            LabelNode lDone = new LabelNode();
            LabelNode lTryS = new LabelNode(), lTryE = new LabelNode(), lCatch = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new TypeInsnNode(INSTANCEOF, AC_CAVEMAP));
            il.add(new JumpInsnNode(IFEQ, lDone));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new TypeInsnNode(CHECKCAST, AC_CAVEMAP));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(GETFIELD, AC_CAVEMAP, "textureLocation", "L" + IDENTIFIER + ";"));
            il.add(new VarInsnNode(ASTORE, 2));
            emitSafeTextureRelease(il, m.tryCatchBlocks, 2, new Object[]{OBJ, AC_CAVEMAP, IDENTIFIER}, null);

            il.add(lTryS);
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(GETFIELD, AC_CAVEMAP, "textureResources", "L" + TEX_RES + ";"));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, lTryE));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, TEX_RES, "close", "()V", false));
            il.add(lTryE);
            il.add(ffull(new Object[]{OBJ, AC_CAVEMAP, IDENTIFIER}));
            il.add(new JumpInsnNode(GOTO, lDone));
            il.add(lCatch);
            il.add(ffull(new Object[]{OBJ, AC_CAVEMAP, IDENTIFIER}, THROWABLE));
            il.add(new InsnNode(POP));

            il.add(lDone);
            il.add(ffull(new Object[]{OBJ}));
            il.add(new InsnNode(RETURN));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, THROWABLE));
            cn.methods.add(m);
        }

        // LRU-64 put helper + clear helper
        cn.methods.add(buildLruPutHelper(AC_CAVEMAP, "oalgo$putAndEvict", 64, "oalgo$closeEntry", "(Ljava/lang/Object;)V"));
        cn.methods.add(buildCloseMapHelper(AC_CAVEMAP, "oalgo$closeMap", "oalgo$closeEntry", "(Ljava/lang/Object;)V"));

        // public static void oalgo$clearCaches()
        {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "oalgo$clearCaches", "()V", null, null);
            InsnList il = m.instructions;
            il.add(new FieldInsnNode(GETSTATIC, AC_CAVEMAP, "CAVE_MAPS_ITEM_FRAME", "Ljava/util/Map;"));
            il.add(new MethodInsnNode(INVOKESTATIC, AC_CAVEMAP, "oalgo$closeMap", "(Ljava/util/Map;)V", false));
            il.add(new FieldInsnNode(GETSTATIC, AC_CAVEMAP, "CAVE_MAPS_HAND", "Ljava/util/Map;"));
            il.add(new MethodInsnNode(INVOKESTATIC, AC_CAVEMAP, "oalgo$closeMap", "(Ljava/util/Map;)V", false));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // Patch getMapFor: replace `aload 4; invokeinterface Map.size()I` -> `oalgo$nextTextureId()`
        // and `invokeinterface Map.put` -> `oalgo$putAndEvict`
        int sizeHits = 0;
        int putHits = 0;
        for (AbstractInsnNode n : getMapFor.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEINTERFACE
                    && MAP.equals(mi.owner) && "size".equals(mi.name) && "()I".equals(mi.desc)) {
                AbstractInsnNode loadMap = prevReal(mi.getPrevious());
                if (loadMap instanceof VarInsnNode vi && vi.getOpcode() == ALOAD) {
                    getMapFor.instructions.insertBefore(loadMap,
                        new MethodInsnNode(INVOKESTATIC, AC_CAVEMAP, "oalgo$nextTextureId", "()I", false));
                    getMapFor.instructions.remove(loadMap);
                    getMapFor.instructions.remove(mi);
                    sizeHits++;
                }
            } else if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEINTERFACE
                    && MAP.equals(mi.owner) && "put".equals(mi.name)
                    && "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;".equals(mi.desc)) {
                getMapFor.instructions.set(mi, new MethodInsnNode(
                    INVOKESTATIC, AC_CAVEMAP, "oalgo$putAndEvict",
                    "(Ljava/util/Map;Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
                putHits++;
            }
        }
        if (sizeHits != 1 || putHits != 1) {
            throw new IllegalStateException("Unexpected CaveMapRenderer.getMapFor shape: sizeHits="
                + sizeHits + " putHits=" + putHits);
        }

        // Initialize oalgo$nextTexId and register LoggingOut hook in <clinit>
        addLoggingOutHook(cn, "oalgo$clearCaches", false);
        InsnList clAdd = new InsnList();
        clAdd.add(new TypeInsnNode(NEW, ATOMIC_INT));
        clAdd.add(new InsnNode(DUP));
        clAdd.add(new MethodInsnNode(INVOKESPECIAL, ATOMIC_INT, "<init>", "()V", false));
        clAdd.add(new FieldInsnNode(PUTSTATIC, AC_CAVEMAP, "oalgo$nextTexId", "L" + ATOMIC_INT + ";"));
        clAdd.add(new MethodInsnNode(INVOKESTATIC, AC_CAVEMAP, "oalgo$registerLifecycleHooks", "()V", false));
        clinit.instructions.insertBefore(requireLastReturn(clinit), clAdd);

        addMarker(cn);
        return true;
    }

    // =========================================================================
    // 2B. AlexsCaves (Citadel): CitadelTextureManager (L-16)
    // =========================================================================

    private static boolean patchCitadelTextureManager(ClassNode cn) {
        if (!AC_CITADEL.equals(cn.name)) {
            throw new IllegalStateException("Expected " + AC_CITADEL + ", got " + cn.name);
        }
        if (hasField(cn, MARKER)) {
            requireMethod(cn, "oalgo$clearVideoTextures", "()V");
            return false;
        }
        requireField(cn, "VIDEO_TEXTURES");
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        MethodNode getVid = requireMethod(cn, "getVideoTexture",
            "(L" + IDENTIFIER + ";II)L" + AC_VFT + ";");

        addNewLruMapHelper(cn);
        replaceStaticMapInitWithLru(cn, clinit, "VIDEO_TEXTURES", HMAP);

        // private static void oalgo$closeVideoEntry(Object keyObj, Object valObj)
        {
            MethodNode m = new MethodNode(
                ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$closeVideoEntry", "(Ljava/lang/Object;Ljava/lang/Object;)V", null, null
            );
            InsnList il = m.instructions;
            LabelNode lAfterKey = new LabelNode();
            LabelNode lTryS = new LabelNode(), lTryE = new LabelNode(), lCatch = new LabelNode(), lEnd = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new TypeInsnNode(INSTANCEOF, IDENTIFIER));
            il.add(new JumpInsnNode(IFEQ, lAfterKey));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new TypeInsnNode(CHECKCAST, IDENTIFIER));
            il.add(new VarInsnNode(ASTORE, 2));
            emitSafeTextureRelease(il, m.tryCatchBlocks, 2, new Object[]{OBJ, OBJ, IDENTIFIER}, lAfterKey);

            il.add(lAfterKey);
            il.add(ffull(new Object[]{OBJ, OBJ}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new TypeInsnNode(INSTANCEOF, AC_VFT));
            il.add(new JumpInsnNode(IFEQ, lEnd));
            il.add(lTryS);
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new TypeInsnNode(CHECKCAST, AC_VFT));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, AC_VFT, "close", "()V", false));
            il.add(lTryE);
            il.add(new JumpInsnNode(GOTO, lEnd));
            il.add(lCatch);
            il.add(ffull(new Object[]{OBJ, OBJ}, THROWABLE));
            il.add(new InsnNode(POP));
            il.add(lEnd);
            il.add(ffull(new Object[]{OBJ, OBJ}));
            il.add(new InsnNode(RETURN));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, THROWABLE));
            cn.methods.add(m);
        }

        cn.methods.add(buildCloseMapHelper(AC_CITADEL, "oalgo$closeVideoMap",
            "oalgo$closeVideoEntry", "(Ljava/lang/Object;Ljava/lang/Object;)V"));

        // public static void oalgo$clearVideoTextures()
        {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "oalgo$clearVideoTextures", "()V", null, null);
            m.instructions.add(new FieldInsnNode(GETSTATIC, AC_CITADEL, "VIDEO_TEXTURES", "Ljava/util/Map;"));
            m.instructions.add(new MethodInsnNode(INVOKESTATIC, AC_CITADEL, "oalgo$closeVideoMap", "(Ljava/util/Map;)V", false));
            m.instructions.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // private static void oalgo$evictVideoTexturesIfNeeded(Identifier keep) (cap 32)
        {
            MethodNode m = new MethodNode(
                ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$evictVideoTexturesIfNeeded", "(L" + IDENTIFIER + ";)V", null, null
            );
            // locals: 0=keep, 1=map, 2=it, 3=entry, 4=k, 5=v, 6=ex
            InsnList il = m.instructions;
            LabelNode lRet = new LabelNode();
            LabelNode lTryS = new LabelNode(), lTryE = new LabelNode(), lCatch = new LabelNode(), lCatchE = new LabelNode();
            LabelNode lLoop = new LabelNode(), lLoopEnd = new LabelNode();

            il.add(new FieldInsnNode(GETSTATIC, AC_CITADEL, "VIDEO_TEXTURES", "Ljava/util/Map;"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "size", "()I", true));
            addIntConst(il, 32);
            il.add(new JumpInsnNode(IF_ICMPLE, lRet));

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(MONITORENTER));
            il.add(lTryS);
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "entrySet", "()Ljava/util/Set;", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 2));

            il.add(lLoop);
            il.add(ffull(new Object[]{IDENTIFIER, MAP, ITER}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "size", "()I", true));
            addIntConst(il, 32);
            il.add(new JumpInsnNode(IF_ICMPLE, lLoopEnd));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lLoopEnd));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, MAP_ENTRY));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP_ENTRY, "getKey", "()Ljava/lang/Object;", true));
            il.add(new VarInsnNode(ASTORE, 4));
            LabelNode lDoEvict = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lDoEvict));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, OBJ, "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(IFNE, lLoop));

            il.add(lDoEvict);
            il.add(ffull(new Object[]{IDENTIFIER, MAP, ITER, MAP_ENTRY, OBJ}));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP_ENTRY, "getValue", "()Ljava/lang/Object;", true));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "remove", "()V", true));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKESTATIC, AC_CITADEL, "oalgo$closeVideoEntry",
                "(Ljava/lang/Object;Ljava/lang/Object;)V", false));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lLoopEnd);
            il.add(ffull(new Object[]{IDENTIFIER, MAP, ITER}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(MONITOREXIT));
            il.add(lTryE);
            il.add(lRet);
            il.add(ffull(new Object[]{IDENTIFIER, MAP}));
            il.add(new InsnNode(RETURN));

            il.add(lCatch);
            il.add(ffull(new Object[]{IDENTIFIER, MAP}, THROWABLE));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(MONITOREXIT));
            il.add(lCatchE);
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new InsnNode(ATHROW));

            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, null));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lCatch, lCatchE, lCatch, null));
            cn.methods.add(m);
        }

        // Hook getVideoTexture before ARETURN
        AbstractInsnNode aret = null;
        for (AbstractInsnNode n = getVid.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == ARETURN) {
                aret = n;
                break;
            }
        }
        if (aret == null) {
            throw new IllegalStateException("Missing ARETURN in CitadelTextureManager.getVideoTexture");
        }
        InsnList evHook = new InsnList();
        evHook.add(new VarInsnNode(ALOAD, 0));
        evHook.add(new MethodInsnNode(INVOKESTATIC, AC_CITADEL, "oalgo$evictVideoTexturesIfNeeded",
            "(L" + IDENTIFIER + ";)V", false));
        getVid.instructions.insertBefore(aret, evHook);

        addLoggingOutHook(cn, "oalgo$clearVideoTextures", true);
        clinit.instructions.insertBefore(
            requireLastReturn(clinit),
            new MethodInsnNode(INVOKESTATIC, AC_CITADEL, "oalgo$registerLifecycleHooks", "()V", false)
        );

        addMarker(cn);
        return true;
    }

    // =========================================================================
    // 2C. AlexsCaves: HologramProjectorBlockRenderer (L-29)
    // =========================================================================

    private static boolean patchHologramProjector(ClassNode cn) {
        if (!AC_HOLO.equals(cn.name)) {
            throw new IllegalStateException("Expected " + AC_HOLO + ", got " + cn.name);
        }
        if (hasField(cn, MARKER)) {
            requireMethod(cn, "oalgo$clearPlayerInfo", "()V");
            return false;
        }
        requireField(cn, "playerInfoMap");
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        MethodNode getPI = requireMethod(cn, "getPlayerInfo",
            "(L" + UUID + ";)Lnet/minecraft/client/multiplayer/PlayerInfo;");

        addNewLruMapHelper(cn);
        replaceStaticMapInitWithLru(cn, clinit, "playerInfoMap", HMAP);
        cn.methods.add(buildLruPutHelper(AC_HOLO, "oalgo$putPlayerInfo", 256, null, null));
        cn.methods.add(buildCloseMapHelper(AC_HOLO, "oalgo$clearMap", null, null));

        // public static void oalgo$clearPlayerInfo()
        {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "oalgo$clearPlayerInfo", "()V", null, null);
            m.instructions.add(new FieldInsnNode(GETSTATIC, AC_HOLO, "playerInfoMap", "Ljava/util/Map;"));
            m.instructions.add(new MethodInsnNode(INVOKESTATIC, AC_HOLO, "oalgo$clearMap", "(Ljava/util/Map;)V", false));
            m.instructions.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        int putHits = 0;
        for (AbstractInsnNode n : getPI.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEINTERFACE
                    && MAP.equals(mi.owner) && "put".equals(mi.name)
                    && "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;".equals(mi.desc)) {
                getPI.instructions.set(mi, new MethodInsnNode(
                    INVOKESTATIC, AC_HOLO, "oalgo$putPlayerInfo",
                    "(Ljava/util/Map;Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
                putHits++;
            }
        }
        if (putHits != 1) {
            throw new IllegalStateException("Expected 1 Map.put in HologramProjectorBlockRenderer.getPlayerInfo, got " + putHits);
        }

        addLoggingOutHook(cn, "oalgo$clearPlayerInfo", false);
        clinit.instructions.insertBefore(
            requireLastReturn(clinit),
            new MethodInsnNode(INVOKESTATIC, AC_HOLO, "oalgo$registerLifecycleHooks", "()V", false)
        );

        addMarker(cn);
        return true;
    }

    // =========================================================================
    // 3. TechPower-Suite (Re-Avaritia): TextureUtils (L-17)
    // =========================================================================

    private static boolean patchAvaritiaTextureUtils(ClassNode cn) {
        if (!TP_TEXUTILS.equals(cn.name)) {
            throw new IllegalStateException("Expected " + TP_TEXUTILS + ", got " + cn.name);
        }
        if (hasField(cn, MARKER)) {
            requireMethod(cn, "oalgo$clearCaches", "()V");
            return false;
        }
        requireField(cn, "CACHE");
        requireField(cn, "BUFFER_CACHE");
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        MethodNode getTex = requireMethod(cn, "getTextureImage", "(L" + IDENTIFIER + ";)L" + NATIVE_IMG + ";");
        MethodNode getBuf = requireMethod(cn, "getBufferedImage", "(L" + IDENTIFIER + ";)Ljava/awt/image/BufferedImage;");

        addNewLruMapHelper(cn);
        replaceStaticMapInitWithLru(cn, clinit, "CACHE", HMAP);
        replaceStaticMapInitWithLru(cn, clinit, "BUFFER_CACHE", HMAP);

        cn.methods.add(buildCloseNativeImgObjHelper());
        cn.methods.add(buildLruPutHelper(TP_TEXUTILS, "oalgo$putNativeImage", 64, "oalgo$closeNativeImgObj", "(Ljava/lang/Object;)V"));
        cn.methods.add(buildLruPutHelper(TP_TEXUTILS, "oalgo$putBufferedImage", 64, null, null));
        cn.methods.add(buildCloseMapHelper(TP_TEXUTILS, "oalgo$closeNativeMap", "oalgo$closeNativeImgObj", "(Ljava/lang/Object;)V"));
        cn.methods.add(buildCloseMapHelper(TP_TEXUTILS, "oalgo$clearPlainMap", null, null));

        // public static void oalgo$clearCaches()
        {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "oalgo$clearCaches", "()V", null, null);
            m.instructions.add(new FieldInsnNode(GETSTATIC, TP_TEXUTILS, "CACHE", "Ljava/util/Map;"));
            m.instructions.add(new MethodInsnNode(INVOKESTATIC, TP_TEXUTILS, "oalgo$closeNativeMap", "(Ljava/util/Map;)V", false));
            m.instructions.add(new FieldInsnNode(GETSTATIC, TP_TEXUTILS, "BUFFER_CACHE", "Ljava/util/Map;"));
            m.instructions.add(new MethodInsnNode(INVOKESTATIC, TP_TEXUTILS, "oalgo$clearPlainMap", "(Ljava/util/Map;)V", false));
            m.instructions.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        int texPuts = 0;
        for (AbstractInsnNode n : getTex.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEINTERFACE
                    && MAP.equals(mi.owner) && "put".equals(mi.name)
                    && "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;".equals(mi.desc)) {
                getTex.instructions.set(mi, new MethodInsnNode(
                    INVOKESTATIC, TP_TEXUTILS, "oalgo$putNativeImage",
                    "(Ljava/util/Map;Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
                texPuts++;
            }
        }
        int bufPuts = 0;
        for (AbstractInsnNode n : getBuf.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEINTERFACE
                    && MAP.equals(mi.owner) && "put".equals(mi.name)
                    && "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;".equals(mi.desc)) {
                getBuf.instructions.set(mi, new MethodInsnNode(
                    INVOKESTATIC, TP_TEXUTILS, "oalgo$putBufferedImage",
                    "(Ljava/util/Map;Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
                bufPuts++;
            }
        }
        if (texPuts != 1 || bufPuts != 1) {
            throw new IllegalStateException("Unexpected TextureUtils put counts: texPuts=" + texPuts + " bufPuts=" + bufPuts);
        }

        addLoggingOutHook(cn, "oalgo$clearCaches", true);
        clinit.instructions.insertBefore(
            requireLastReturn(clinit),
            new MethodInsnNode(INVOKESTATIC, TP_TEXUTILS, "oalgo$registerLifecycleHooks", "()V", false)
        );

        addMarker(cn);
        return true;
    }

    // =========================================================================
    // 4. ETF-EMF-Suite: ETFUtils2 & ETFManager (L-18)
    // =========================================================================

    private static boolean patchEtfUtils2(ClassNode cn) {
        if (!ETF_UTILS2.equals(cn.name)) {
            throw new IllegalStateException("Expected " + ETF_UTILS2 + ", got " + cn.name);
        }
        if (hasField(cn, MARKER)) {
            requireMethod(cn, "oalgo$clearRegisteredImages", "()V");
            return false;
        }
        requireField(cn, "REGISTERED_IMAGES");
        MethodNode keep = requireMethod(cn, "keepNativeImageCopy", "(L" + IDENTIFIER + ";L" + NATIVE_IMG + ";)V");
        MethodNode getCopy = requireMethod(cn, "getRegisteredNativeImageCopyElseNull", "(L" + IDENTIFIER + ";)L" + NATIVE_IMG + ";");
        MethodNode regLam = requireMethod(cn, "lambda$registerNativeImageToIdentifier$0", "(L" + NATIVE_IMG + ";L" + IDENTIFIER + ";)V");

        cn.methods.add(buildCloseNativeImgObjHelper());
        cn.methods.add(buildCloseMapHelper(ETF_UTILS2, "oalgo$closeRegisteredImagesMap", "oalgo$closeNativeImgObj", "(Ljava/lang/Object;)V"));

        // public static void oalgo$clearRegisteredImages()
        {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "oalgo$clearRegisteredImages", "()V", null, null);
            m.instructions.add(new FieldInsnNode(GETSTATIC, ETF_UTILS2, "REGISTERED_IMAGES", "Ljava/util/Map;"));
            m.instructions.add(new MethodInsnNode(INVOKESTATIC, ETF_UTILS2, "oalgo$closeRegisteredImagesMap", "(Ljava/util/Map;)V", false));
            m.instructions.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // Synchronized put helper for REGISTERED_IMAGES so put+old.close never races with getRegisteredNativeImageCopyElseNull or clear
        // private static Object oalgo$syncPutRegisteredImage(Map map, Object key, Object val)
        {
            MethodNode m = new MethodNode(
                ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$syncPutRegisteredImage",
                "(Ljava/util/Map;Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;",
                null,
                null
            );
            InsnList il = m.instructions;
            LabelNode lTryS = new LabelNode(), lTryE = new LabelNode(), lCatch = new LabelNode(), lCatchE = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(MONITORENTER));
            il.add(lTryS);
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(MONITOREXIT));
            il.add(lTryE);
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(ARETURN));
            il.add(lCatch);
            il.add(ffull(new Object[]{MAP, OBJ, OBJ}, THROWABLE));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(MONITOREXIT));
            il.add(lCatchE);
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ATHROW));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, null));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lCatch, lCatchE, lCatch, null));
            cn.methods.add(m);
        }

        // Redirect REGISTERED_IMAGES.put in keepNativeImageCopy and lambda$registerNativeImageToIdentifier$0
        int keepPuts = redirectFieldMapPut(keep, ETF_UTILS2, "REGISTERED_IMAGES", "oalgo$syncPutRegisteredImage");
        int lamPuts = redirectFieldMapPut(regLam, ETF_UTILS2, "REGISTERED_IMAGES", "oalgo$syncPutRegisteredImage");
        if (keepPuts != 1 || lamPuts != 1) {
            throw new IllegalStateException("Unexpected ETFUtils2 REGISTERED_IMAGES.put counts: keep=" + keepPuts + " lam=" + lamPuts);
        }

        // Synchronize getRegisteredNativeImageCopyElseNull body on REGISTERED_IMAGES (prevents NativeImage UAF during clear!)
        getCopy.instructions.clear();
        getCopy.tryCatchBlocks.clear();
        getCopy.localVariables = null;
        {
            // locals: 0=id, 1=map, 2=img, 3=copy, 4=ex
            InsnList il = getCopy.instructions;
            LabelNode lTryS = new LabelNode(), lTryE = new LabelNode(), lCatch = new LabelNode(), lCatchE = new LabelNode();
            LabelNode lNotNull = new LabelNode();
            il.add(new FieldInsnNode(GETSTATIC, ETF_UTILS2, "REGISTERED_IMAGES", "Ljava/util/Map;"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(MONITORENTER));
            il.add(lTryS);
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, NATIVE_IMG));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNONNULL, lNotNull));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(MONITOREXIT));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));

            il.add(lNotNull);
            il.add(ffull(new Object[]{IDENTIFIER, MAP, NATIVE_IMG}));
            il.add(new TypeInsnNode(NEW, NATIVE_IMG));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, NATIVE_IMG, "getWidth", "()I", false));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, NATIVE_IMG, "getHeight", "()I", false));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKESPECIAL, NATIVE_IMG, "<init>", "(IIZ)V", false));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, NATIVE_IMG, "copyFrom", "(L" + NATIVE_IMG + ";)V", false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(MONITOREXIT));
            il.add(lTryE);
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(ARETURN));

            il.add(lCatch);
            il.add(ffull(new Object[]{IDENTIFIER, MAP}, THROWABLE));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(MONITOREXIT));
            il.add(lCatchE);
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ATHROW));

            getCopy.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, null));
            getCopy.tryCatchBlocks.add(new TryCatchBlockNode(lCatch, lCatchE, lCatch, null));
        }

        addMarker(cn);
        return true;
    }

    private static int redirectFieldMapPut(MethodNode mn, String owner, String fieldName, String helperName) {
        int hits = 0;
        boolean sawField = false;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC
                    && owner.equals(fi.owner) && fieldName.equals(fi.name)) {
                sawField = true;
            } else if (sawField && n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEINTERFACE
                    && MAP.equals(mi.owner) && "put".equals(mi.name)
                    && "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;".equals(mi.desc)) {
                mn.instructions.set(mi, new MethodInsnNode(
                    INVOKESTATIC, owner, helperName,
                    "(Ljava/util/Map;Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
                sawField = false;
                hits++;
            } else if (n instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC) {
                sawField = false;
            }
        }
        return hits;
    }

    private static boolean patchEtfManager(ClassNode cn) {
        if (!ETF_MGR.equals(cn.name)) {
            throw new IllegalStateException("Expected " + ETF_MGR + ", got " + cn.name);
        }
        if (hasField(cn, MARKER)) {
            return false;
        }
        // Prefer oalgo$resetInstanceImpl() (installed by patch_opt_models_veil_etf_26_4), fallback to resetInstance()
        MethodNode target = findMethod(cn, "oalgo$resetInstanceImpl", "()V");
        if (target == null) {
            target = requireMethod(cn, "resetInstance", "()V");
        }
        InsnNode ret = requireLastReturn(target);
        target.instructions.insertBefore(ret, new MethodInsnNode(
            INVOKESTATIC, ETF_UTILS2, "oalgo$clearRegisteredImages", "()V", false));

        addMarker(cn);
        return true;
    }

    // =========================================================================
    // 5A. IronsSpellbooks: StatueTextureManager (L-19)
    // =========================================================================

    private static boolean patchStatueTextureManager(ClassNode cn) {
        if (!ISS_STATUE.equals(cn.name)) {
            throw new IllegalStateException("Expected " + ISS_STATUE + ", got " + cn.name);
        }
        if (hasField(cn, MARKER)) {
            requireMethod(cn, "oalgo$clearTextures", "()V");
            return false;
        }
        requireField(cn, "TEXTURES");
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        MethodNode lookup = requireMethod(cn, "lookupUUID",
            "(L" + UUID + ";)Lio/redspace/ironslib/statue/client/StatueTextureHolder;");
        MethodNode regTex = requireMethod(cn, "registerStatueTexture",
            "(L" + UUID + ";Lio/redspace/ironslib/patreon/data/PatreonPermissions;L" + NATIVE_IMG
            + ";Lnet/minecraft/world/entity/player/PlayerModelType;)V");

        // Add private static final LinkedHashMap oalgo$lruResources
        cn.fields.add(new FieldNode(
            ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
            "oalgo$lruResources", "L" + LHMAP + ";", null, null
        ));

        // private static void oalgo$closeStatueEntry(UUID id, TextureResources res)
        {
            MethodNode m = new MethodNode(
                ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$closeStatueEntry", "(L" + UUID + ";L" + TEX_RES + ";)V", null, null
            );
            InsnList il = m.instructions;
            LabelNode lAfterRel = new LabelNode();
            LabelNode lTryS = new LabelNode(), lTryE = new LabelNode(), lCatch = new LabelNode(), lEnd = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lAfterRel));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESTATIC, ISS_STATUE, "IdentifierFromUuid",
                "(L" + UUID + ";)L" + IDENTIFIER + ";", false));
            il.add(new VarInsnNode(ASTORE, 2));
            emitSafeTextureRelease(il, m.tryCatchBlocks, 2, new Object[]{UUID, TEX_RES, IDENTIFIER}, lAfterRel);

            il.add(lAfterRel);
            il.add(ffull(new Object[]{UUID, TEX_RES}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lEnd));
            il.add(lTryS);
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, TEX_RES, "close", "()V", false));
            il.add(lTryE);
            il.add(new JumpInsnNode(GOTO, lEnd));
            il.add(lCatch);
            il.add(ffull(new Object[]{UUID, TEX_RES}, THROWABLE));
            il.add(new InsnNode(POP));
            il.add(lEnd);
            il.add(ffull(new Object[]{UUID, TEX_RES}));
            il.add(new InsnNode(RETURN));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, THROWABLE));
            cn.methods.add(m);
        }

        // private static void oalgo$touchLru(UUID id)
        {
            MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$touchLru", "(L" + UUID + ";)V", null, null);
            InsnList il = m.instructions;
            LabelNode lRet = new LabelNode();
            LabelNode lTryS = new LabelNode(), lTryE = new LabelNode(), lCatch = new LabelNode(), lCatchE = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lRet));
            il.add(new FieldInsnNode(GETSTATIC, ISS_STATUE, "oalgo$lruResources", "L" + LHMAP + ";"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(MONITORENTER));
            il.add(lTryS);
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LHMAP, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(MONITOREXIT));
            il.add(lTryE);
            il.add(lRet);
            il.add(ffull(new Object[]{UUID}));
            il.add(new InsnNode(RETURN));
            il.add(lCatch);
            il.add(ffull(new Object[]{UUID, LHMAP}, THROWABLE));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(MONITOREXIT));
            il.add(lCatchE);
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ATHROW));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, null));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lCatch, lCatchE, lCatch, null));
            cn.methods.add(m);
        }

        // private static void oalgo$recordAndEvict(UUID id, TextureResources res) (LRU-128)
        {
            MethodNode m = new MethodNode(
                ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$recordAndEvict", "(L" + UUID + ";L" + TEX_RES + ";)V", null, null
            );
            // locals: 0=id, 1=res, 2=lru, 3=prev, 4=it, 5=entry, 6=evUuid, 7=evRes, 8=ex
            InsnList il = m.instructions;
            LabelNode lRet = new LabelNode();
            LabelNode lTryS = new LabelNode(), lTryE = new LabelNode(), lCatch = new LabelNode(), lCatchE = new LabelNode();
            LabelNode lLoop = new LabelNode(), lLoopEnd = new LabelNode();
            LabelNode lPrevCloseS = new LabelNode(), lPrevCloseE = new LabelNode(), lPrevCloseC = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lRet));
            il.add(new FieldInsnNode(GETSTATIC, ISS_STATUE, "oalgo$lruResources", "L" + LHMAP + ";"));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(MONITORENTER));
            il.add(lTryS);
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LHMAP, "put",
                "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, TEX_RES));
            il.add(new VarInsnNode(ASTORE, 3));

            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, lLoop));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IF_ACMPEQ, lLoop));
            il.add(lPrevCloseS);
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, TEX_RES, "close", "()V", false));
            il.add(lPrevCloseE);
            il.add(new JumpInsnNode(GOTO, lLoop));
            il.add(lPrevCloseC);
            il.add(ffull(new Object[]{UUID, TEX_RES, LHMAP, TEX_RES}, THROWABLE));
            il.add(new InsnNode(POP));

            // while (lru.size() > 128)
            il.add(lLoop);
            il.add(ffull(new Object[]{UUID, TEX_RES, LHMAP, TEX_RES}));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LHMAP, "size", "()I", false));
            addIntConst(il, 128);
            il.add(new JumpInsnNode(IF_ICMPLE, lLoopEnd));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LHMAP, "entrySet", "()Ljava/util/Set;", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lLoopEnd));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, MAP_ENTRY));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP_ENTRY, "getKey", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, UUID));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP_ENTRY, "getValue", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, TEX_RES));
            il.add(new VarInsnNode(ASTORE, 7));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "remove", "()V", true));
            il.add(new FieldInsnNode(GETSTATIC, ISS_STATUE, "TEXTURES", "L" + CHM + ";"));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKESTATIC, ISS_STATUE, "oalgo$closeStatueEntry",
                "(L" + UUID + ";L" + TEX_RES + ";)V", false));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lLoopEnd);
            il.add(ffull(new Object[]{UUID, TEX_RES, LHMAP, TEX_RES}));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(MONITOREXIT));
            il.add(lTryE);
            il.add(lRet);
            il.add(ffull(new Object[]{UUID, TEX_RES}));
            il.add(new InsnNode(RETURN));

            il.add(lCatch);
            il.add(ffull(new Object[]{UUID, TEX_RES, LHMAP}, THROWABLE));
            il.add(new VarInsnNode(ASTORE, 8));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(MONITOREXIT));
            il.add(lCatchE);
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new InsnNode(ATHROW));

            m.tryCatchBlocks.add(new TryCatchBlockNode(lPrevCloseS, lPrevCloseE, lPrevCloseC, THROWABLE));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, null));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lCatch, lCatchE, lCatch, null));
            cn.methods.add(m);
        }

        // public static void oalgo$clearTextures()
        {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "oalgo$clearTextures", "()V", null, null);
            // locals: 0=lru, 1=it, 2=entry, 3=k, 4=v, 5=ex
            InsnList il = m.instructions;
            LabelNode lTryS = new LabelNode(), lTryE = new LabelNode(), lCatch = new LabelNode(), lCatchE = new LabelNode();
            LabelNode lLoop = new LabelNode(), lLoopEnd = new LabelNode();

            il.add(new FieldInsnNode(GETSTATIC, ISS_STATUE, "oalgo$lruResources", "L" + LHMAP + ";"));
            il.add(new VarInsnNode(ASTORE, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(MONITORENTER));
            il.add(lTryS);
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LHMAP, "entrySet", "()Ljava/util/Set;", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(lLoop);
            il.add(ffull(new Object[]{LHMAP, ITER}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lLoopEnd));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, MAP_ENTRY));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP_ENTRY, "getKey", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, UUID));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP_ENTRY, "getValue", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, TEX_RES));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKESTATIC, ISS_STATUE, "oalgo$closeStatueEntry",
                "(L" + UUID + ";L" + TEX_RES + ";)V", false));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lLoopEnd);
            il.add(ffull(new Object[]{LHMAP, ITER}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LHMAP, "clear", "()V", false));
            il.add(new FieldInsnNode(GETSTATIC, ISS_STATUE, "TEXTURES", "L" + CHM + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "clear", "()V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(MONITOREXIT));
            il.add(lTryE);
            il.add(new InsnNode(RETURN));

            il.add(lCatch);
            il.add(ffull(new Object[]{LHMAP}, THROWABLE));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(MONITOREXIT));
            il.add(lCatchE);
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new InsnNode(ATHROW));

            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, null));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lCatch, lCatchE, lCatch, null));
            cn.methods.add(m);
        }

        cn.methods.add(buildCloseNativeImgObjHelper());

        // Patch lookupUUID: touch LRU on hit (before 1st ARETURN), record placeholder on miss (after TEXTURES.put + POP)
        int arets = 0;
        int missPuts = 0;
        for (AbstractInsnNode n : lookup.instructions.toArray()) {
            if (n.getOpcode() == ARETURN) {
                arets++;
                if (arets == 1) {
                    InsnList touch = new InsnList();
                    touch.add(new VarInsnNode(ALOAD, 0));
                    touch.add(new MethodInsnNode(INVOKESTATIC, ISS_STATUE, "oalgo$touchLru", "(L" + UUID + ";)V", false));
                    lookup.instructions.insertBefore(n, touch);
                }
            } else if (n instanceof MethodInsnNode mi && CHM.equals(mi.owner) && "put".equals(mi.name)) {
                AbstractInsnNode pop = nextReal(mi.getNext());
                if (pop != null && pop.getOpcode() == POP) {
                    InsnList rec = new InsnList();
                    rec.add(new VarInsnNode(ALOAD, 0));
                    rec.add(new InsnNode(ACONST_NULL));
                    rec.add(new MethodInsnNode(INVOKESTATIC, ISS_STATUE, "oalgo$recordAndEvict",
                        "(L" + UUID + ";L" + TEX_RES + ";)V", false));
                    lookup.instructions.insert(pop, rec);
                    missPuts++;
                }
            }
        }
        if (arets != 2 || missPuts != 1) {
            throw new IllegalStateException("Unexpected StatueTextureManager.lookupUUID shape: arets=" + arets + " missPuts=" + missPuts);
        }

        // Patch registerStatueTexture: capture TextureResources in local 5, recordAndEvict, and close uploaded NativeImage (local 2)
        int from2dHits = 0;
        for (AbstractInsnNode n : regTex.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESTATIC
                    && TEX_RES.equals(mi.owner) && "from2dImage".equals(mi.name)) {
                InsnList cap = new InsnList();
                cap.add(new InsnNode(DUP));
                cap.add(new VarInsnNode(ASTORE, 5));
                regTex.instructions.insert(mi, cap);
                from2dHits++;
            }
        }
        if (from2dHits != 1) {
            throw new IllegalStateException("Expected 1 TextureResources.from2dImage in registerStatueTexture, got " + from2dHits);
        }
        InsnNode regRet = requireLastReturn(regTex);
        InsnList tail = new InsnList();
        tail.add(new VarInsnNode(ALOAD, 0));
        tail.add(new VarInsnNode(ALOAD, 5));
        tail.add(new MethodInsnNode(INVOKESTATIC, ISS_STATUE, "oalgo$recordAndEvict",
            "(L" + UUID + ";L" + TEX_RES + ";)V", false));
        tail.add(new VarInsnNode(ALOAD, 2));
        tail.add(new MethodInsnNode(INVOKESTATIC, ISS_STATUE, "oalgo$closeNativeImgObj", "(Ljava/lang/Object;)V", false));
        regTex.instructions.insertBefore(regRet, tail);

        // Initialize oalgo$lruResources and register LoggingOut hook in <clinit>
        addLoggingOutHook(cn, "oalgo$clearTextures", false);
        InsnList clAdd = new InsnList();
        clAdd.add(new TypeInsnNode(NEW, LHMAP));
        clAdd.add(new InsnNode(DUP));
        clAdd.add(new IntInsnNode(BIPUSH, 16));
        clAdd.add(new LdcInsnNode(0.75f));
        clAdd.add(new InsnNode(ICONST_1));
        clAdd.add(new MethodInsnNode(INVOKESPECIAL, LHMAP, "<init>", "(IFZ)V", false));
        clAdd.add(new FieldInsnNode(PUTSTATIC, ISS_STATUE, "oalgo$lruResources", "L" + LHMAP + ";"));
        clAdd.add(new MethodInsnNode(INVOKESTATIC, ISS_STATUE, "oalgo$registerLifecycleHooks", "()V", false));
        clinit.instructions.insertBefore(requireLastReturn(clinit), clAdd);

        addMarker(cn);
        return true;
    }

    // =========================================================================
    // 5B. IronsSpellbooks: ClientMagicData (L-28)
    // =========================================================================

    private static boolean patchClientMagicData(ClassNode cn) {
        if (!ISS_MAGIC.equals(cn.name)) {
            throw new IllegalStateException("Expected " + ISS_MAGIC + ", got " + cn.name);
        }
        if (hasField(cn, MARKER)) {
            requireMethod(cn, "oalgo$clearSyncedData", "()V");
            return false;
        }
        requireField(cn, "playerSyncedDataLookup");
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        MethodNode handleSynced = requireMethod(cn, "handlePlayerSyncedData",
            "(Lio/redspace/ironsspellbooks/capabilities/magic/SyncedSpellData;)V");

        // Add private static volatile WeakReference oalgo$lastLevel
        cn.fields.add(new FieldNode(
            ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC,
            "oalgo$lastLevel", "L" + WEAK_REF + ";", null, null
        ));

        // public static void oalgo$clearSyncedData()
        {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "oalgo$clearSyncedData", "()V", null, null);
            InsnList il = m.instructions;
            LabelNode lTryS = new LabelNode(), lTryE = new LabelNode(), lCatch = new LabelNode(), lCatchE = new LabelNode();
            il.add(new FieldInsnNode(GETSTATIC, ISS_MAGIC, "playerSyncedDataLookup", "L" + HMAP + ";"));
            il.add(new VarInsnNode(ASTORE, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(MONITORENTER));
            il.add(lTryS);
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, HMAP, "clear", "()V", false));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTSTATIC, ISS_MAGIC, "oalgo$lastLevel", "L" + WEAK_REF + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(MONITOREXIT));
            il.add(lTryE);
            il.add(new InsnNode(RETURN));
            il.add(lCatch);
            il.add(ffull(new Object[]{HMAP}, THROWABLE));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(MONITOREXIT));
            il.add(lCatchE);
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ATHROW));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, null));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lCatch, lCatchE, lCatch, null));
            cn.methods.add(m);
        }

        // private static void oalgo$checkLevelChangeAndBound()
        {
            MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$checkLevelChangeAndBound", "()V", null, null);
            // locals: 0=mc, 1=cur, 2=ref
            InsnList il = m.instructions;
            LabelNode lTryS = new LabelNode(), lTryE = new LabelNode(), lCatch = new LabelNode(), lAfterLvl = new LabelNode();
            LabelNode lCurNonNull = new LabelNode(), lSameLevel = new LabelNode(), lDone = new LabelNode();

            il.add(lTryS);
            il.add(new MethodInsnNode(INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
            il.add(new VarInsnNode(ASTORE, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lTryE));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, MC, "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNONNULL, lCurNonNull));
            il.add(new MethodInsnNode(INVOKESTATIC, ISS_MAGIC, "oalgo$clearSyncedData", "()V", false));
            il.add(new JumpInsnNode(GOTO, lTryE));

            il.add(lCurNonNull);
            il.add(ffull(new Object[]{MC, "net/minecraft/client/multiplayer/ClientLevel"}));
            il.add(new FieldInsnNode(GETSTATIC, ISS_MAGIC, "oalgo$lastLevel", "L" + WEAK_REF + ";"));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lSameLevel));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, WEAK_REF, "get", "()Ljava/lang/Object;", false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IF_ACMPEQ, lTryE));

            il.add(lSameLevel);
            il.add(ffull(new Object[]{MC, "net/minecraft/client/multiplayer/ClientLevel", WEAK_REF}));
            il.add(new MethodInsnNode(INVOKESTATIC, ISS_MAGIC, "oalgo$clearSyncedData", "()V", false));
            il.add(new TypeInsnNode(NEW, WEAK_REF));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESPECIAL, WEAK_REF, "<init>", "(Ljava/lang/Object;)V", false));
            il.add(new FieldInsnNode(PUTSTATIC, ISS_MAGIC, "oalgo$lastLevel", "L" + WEAK_REF + ";"));

            il.add(lTryE);
            il.add(ffull(new Object[]{}));
            il.add(new JumpInsnNode(GOTO, lAfterLvl));
            il.add(lCatch);
            il.add(ffull(new Object[]{}, THROWABLE));
            il.add(new InsnNode(POP));

            il.add(lAfterLvl);
            il.add(ffull(new Object[]{}));
            il.add(new FieldInsnNode(GETSTATIC, ISS_MAGIC, "playerSyncedDataLookup", "L" + HMAP + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, HMAP, "size", "()I", false));
            addIntConst(il, 512);
            il.add(new JumpInsnNode(IF_ICMPLT, lDone));
            il.add(new FieldInsnNode(GETSTATIC, ISS_MAGIC, "playerSyncedDataLookup", "L" + HMAP + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, HMAP, "clear", "()V", false));

            il.add(lDone);
            il.add(ffull(new Object[]{}));
            il.add(new InsnNode(RETURN));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, THROWABLE));
            cn.methods.add(m);
        }

        // Hook handlePlayerSyncedData entry
        handleSynced.instructions.insertBefore(
            handleSynced.instructions.getFirst(),
            new MethodInsnNode(INVOKESTATIC, ISS_MAGIC, "oalgo$checkLevelChangeAndBound", "()V", false)
        );

        // Register BOTH LoggingOut AND client LevelEvent.Unload listeners
        addLoggingOutHook(cn, "oalgo$clearSyncedData", false);
        {
            // private static void oalgo$onLevelUnload(LevelEvent$Unload e)
            MethodNode onUnl = new MethodNode(
                ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$onLevelUnload", "(L" + LEVEL_UNLOAD + ";)V", null, null
            );
            InsnList il = onUnl.instructions;
            LabelNode lEnd = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lEnd));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL_UNLOAD, "getLevel", "()L" + LEVEL_ACCESSOR + ";", false));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lEnd));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, LEVEL_ACCESSOR, "isClientSide", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lEnd));
            il.add(new MethodInsnNode(INVOKESTATIC, ISS_MAGIC, "oalgo$clearSyncedData", "()V", false));
            il.add(lEnd);
            il.add(ffull(new Object[]{LEVEL_UNLOAD}));
            il.add(new InsnNode(RETURN));
            cn.methods.add(onUnl);

            // private static void oalgo$registerUnloadHook()
            MethodNode regUnl = new MethodNode(
                ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$registerUnloadHook", "()V", null, null
            );
            InsnList ril = regUnl.instructions;
            LabelNode lTryS = new LabelNode(), lTryE = new LabelNode(), lCatch = new LabelNode(), lRet = new LabelNode();
            ril.add(lTryS);
            ril.add(new FieldInsnNode(GETSTATIC, NEOFORGE, "EVENT_BUS", "L" + EVENT_BUS + ";"));
            ril.add(new VarInsnNode(ASTORE, 0));
            ril.add(new VarInsnNode(ALOAD, 0));
            ril.add(new JumpInsnNode(IFNULL, lTryE));
            ril.add(new VarInsnNode(ALOAD, 0));
            ril.add(new LdcInsnNode(Type.getObjectType(LEVEL_UNLOAD)));
            ril.add(consumerLambda(ISS_MAGIC, "oalgo$onLevelUnload", LEVEL_UNLOAD));
            ril.add(new MethodInsnNode(INVOKEINTERFACE, EVENT_BUS, "addListener",
                "(Ljava/lang/Class;Ljava/util/function/Consumer;)V", true));
            ril.add(lTryE);
            ril.add(ffull(new Object[]{}));
            ril.add(new JumpInsnNode(GOTO, lRet));
            ril.add(lCatch);
            ril.add(ffull(new Object[]{}, THROWABLE));
            ril.add(new InsnNode(POP));
            ril.add(lRet);
            ril.add(ffull(new Object[]{}));
            ril.add(new InsnNode(RETURN));
            regUnl.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, THROWABLE));
            cn.methods.add(regUnl);
        }

        InsnList clAdd = new InsnList();
        clAdd.add(new MethodInsnNode(INVOKESTATIC, ISS_MAGIC, "oalgo$registerLifecycleHooks", "()V", false));
        clAdd.add(new MethodInsnNode(INVOKESTATIC, ISS_MAGIC, "oalgo$registerUnloadHook", "()V", false));
        clinit.instructions.insertBefore(requireLastReturn(clinit), clAdd);

        addMarker(cn);
        return true;
    }

    // =========================================================================
    // 6A. JourneyMap: IgnSkin (L-20) — preserves all patch_xhbh_ui_menus anchors!
    // =========================================================================

    private static boolean patchIgnSkin(ClassNode cn) {
        if (!JM_IGNSKIN.equals(cn.name)) {
            throw new IllegalStateException("Expected " + JM_IGNSKIN + ", got " + cn.name);
        }
        if (hasField(cn, MARKER)) {
            requireMethod(cn, "oalgo$clearCaches", "()V");
            return false;
        }
        requireField(cn, "faceImageCache");
        requireField(cn, "nativeImageCache");
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        MethodNode getFace = requireMethod(cn, "getFace",
            "(Lcom/mojang/authlib/GameProfile;)L" + JM_DYN_TEX + ";");
        MethodNode lam = requireMethod(cn, "lambda$getFace$0",
            "(Lcom/mojang/authlib/GameProfile;Lcom/mojang/authlib/GameProfile;)V");

        addNewLruMapHelper(cn);
        replaceStaticMapInitWithLru(cn, clinit, "faceImageCache", CHM);
        replaceStaticMapInitWithLru(cn, clinit, "nativeImageCache", CHM);

        // private static void oalgo$closeFaceTexture(Object keyObj, Object texObj)
        // Releases "journeymap:skin/<uuid>" from TextureManager and closes JmDynamicTexture safely.
        {
            MethodNode m = new MethodNode(
                ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$closeFaceTexture", "(Ljava/lang/Object;Ljava/lang/Object;)V", null, null
            );
            InsnList il = m.instructions;
            LabelNode lAfterKey = new LabelNode();
            LabelNode lTryS = new LabelNode(), lTryE = new LabelNode(), lCatch = new LabelNode(), lEnd = new LabelNode();
            LabelNode lKeyTryS = new LabelNode(), lKeyTryE = new LabelNode(), lKeyCatch = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lAfterKey));
            il.add(lKeyTryS);
            il.add(new LdcInsnNode("journeymap"));
            il.add(new TypeInsnNode(NEW, "java/lang/StringBuilder"));
            il.add(new InsnNode(DUP));
            il.add(new LdcInsnNode("skin/"));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(Ljava/lang/String;)V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, OBJ, "toString", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append",
                "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(INVOKESTATIC, IDENTIFIER, "fromNamespaceAndPath",
                "(Ljava/lang/String;Ljava/lang/String;)L" + IDENTIFIER + ";", false));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new MethodInsnNode(INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, lKeyTryE));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, MC, "getTextureManager", "()L" + TEX_MGR + ";", false));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new JumpInsnNode(IFNULL, lKeyTryE));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, TEX_MGR, "release", "(L" + IDENTIFIER + ";)V", false));
            il.add(lKeyTryE);
            il.add(ffull(new Object[]{OBJ, OBJ}));
            il.add(new JumpInsnNode(GOTO, lAfterKey));
            il.add(lKeyCatch);
            il.add(ffull(new Object[]{OBJ, OBJ}, THROWABLE));
            il.add(new InsnNode(POP));

            il.add(lAfterKey);
            il.add(ffull(new Object[]{OBJ, OBJ}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new TypeInsnNode(INSTANCEOF, JM_DYN_TEX));
            il.add(new JumpInsnNode(IFEQ, lEnd));
            il.add(lTryS);
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new TypeInsnNode(CHECKCAST, JM_DYN_TEX));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, JM_DYN_TEX, "close", "()V", false));
            il.add(lTryE);
            il.add(new JumpInsnNode(GOTO, lEnd));
            il.add(lCatch);
            il.add(ffull(new Object[]{OBJ, OBJ}, THROWABLE));
            il.add(new InsnNode(POP));
            il.add(lEnd);
            il.add(ffull(new Object[]{OBJ, OBJ}));
            il.add(new InsnNode(RETURN));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lKeyTryS, lKeyTryE, lKeyCatch, THROWABLE));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, THROWABLE));
            cn.methods.add(m);
        }

        cn.methods.add(buildCloseNativeImgObjHelper());
        cn.methods.add(buildLruPutHelper(JM_IGNSKIN, "oalgo$putFaceTexture", 256,
            "oalgo$closeFaceTexture", "(Ljava/lang/Object;Ljava/lang/Object;)V"));
        // For nativeImageCache, lambda$getFace$0 already closes returned `prev`, so only evict-close evicted entries
        // (calling close on prev here is also idempotent because NativeImage.close() checks pixels != 0L,
        //  AND keeping lambda$getFace$0's original prev.close() preserves patch_xhbh_ui_menus_26_4's check!)
        cn.methods.add(buildLruPutHelper(JM_IGNSKIN, "oalgo$putNativeImage", 256,
            "oalgo$closeNativeImgObj", "(Ljava/lang/Object;)V"));
        cn.methods.add(buildCloseMapHelper(JM_IGNSKIN, "oalgo$closeFaceMap",
            "oalgo$closeFaceTexture", "(Ljava/lang/Object;Ljava/lang/Object;)V"));
        cn.methods.add(buildCloseMapHelper(JM_IGNSKIN, "oalgo$closeNativeMap",
            "oalgo$closeNativeImgObj", "(Ljava/lang/Object;)V"));

        // public static void oalgo$clearCaches()
        {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "oalgo$clearCaches", "()V", null, null);
            InsnList il = m.instructions;
            il.add(new FieldInsnNode(GETSTATIC, JM_IGNSKIN, "faceImageCache", "Ljava/util/Map;"));
            il.add(new MethodInsnNode(INVOKESTATIC, JM_IGNSKIN, "oalgo$closeFaceMap", "(Ljava/util/Map;)V", false));
            il.add(new FieldInsnNode(GETSTATIC, JM_IGNSKIN, "nativeImageCache", "Ljava/util/Map;"));
            il.add(new MethodInsnNode(INVOKESTATIC, JM_IGNSKIN, "oalgo$closeNativeMap", "(Ljava/util/Map;)V", false));
            if (hasField(cn, "oalgo$skinAttempts")) {
                il.add(new FieldInsnNode(GETSTATIC, JM_IGNSKIN, "oalgo$skinAttempts", "Ljava/util/Map;"));
                il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "clear", "()V", true));
            }
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // In getFace():
        //  1) nativeImageCache.get(uuid) -> nativeImageCache.remove(uuid) (transfers sole NativeImage ownership!)
        //  2) faceImageCache.put(uuid, tex) -> oalgo$putFaceTexture(faceImageCache, uuid, tex)
        int nativeGets = 0;
        int facePuts = 0;
        String lastMapField = null;
        for (AbstractInsnNode n : getFace.instructions.toArray()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC && JM_IGNSKIN.equals(fi.owner)) {
                lastMapField = fi.name;
            } else if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEINTERFACE && MAP.equals(mi.owner)) {
                if ("nativeImageCache".equals(lastMapField) && "get".equals(mi.name)
                        && "(Ljava/lang/Object;)Ljava/lang/Object;".equals(mi.desc)) {
                    mi.name = "remove";
                    nativeGets++;
                    lastMapField = null;
                } else if ("faceImageCache".equals(lastMapField) && "put".equals(mi.name)
                        && "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;".equals(mi.desc)) {
                    getFace.instructions.set(mi, new MethodInsnNode(
                        INVOKESTATIC, JM_IGNSKIN, "oalgo$putFaceTexture",
                        "(Ljava/util/Map;Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
                    facePuts++;
                    lastMapField = null;
                }
            }
        }
        if (nativeGets != 1 || facePuts != 1) {
            throw new IllegalStateException("Unexpected IgnSkin.getFace shape: nativeGets="
                + nativeGets + " facePuts=" + facePuts);
        }

        // In lambda$getFace$0(): nativeImageCache.put(id, img) -> oalgo$putNativeImage(...)
        int lamPuts = redirectFieldMapPut(lam, JM_IGNSKIN, "nativeImageCache", "oalgo$putNativeImage");
        if (lamPuts != 1) {
            throw new IllegalStateException("Expected 1 nativeImageCache.put in IgnSkin.lambda$getFace$0, got " + lamPuts);
        }

        addLoggingOutHook(cn, "oalgo$clearCaches", false);
        clinit.instructions.insertBefore(
            requireLastReturn(clinit),
            new MethodInsnNode(INVOKESTATIC, JM_IGNSKIN, "oalgo$registerLifecycleHooks", "()V", false)
        );

        addMarker(cn);
        return true;
    }

    // =========================================================================
    // 6B. JourneyMap: JMChunkFile (L-20) — bounded Deflater/Inflater pool + .end()
    // =========================================================================

    private static boolean patchJmChunkFile(ClassNode cn) {
        if (!JM_CHUNK.equals(cn.name)) {
            throw new IllegalStateException("Expected " + JM_CHUNK + ", got " + cn.name);
        }
        if (hasField(cn, MARKER)) {
            requireMethod(cn, "oalgo$clearZlibPools", "()V");
            return false;
        }
        requireField(cn, "LOCAL_DEFLATER");
        requireField(cn, "LOCAL_INFLATER");
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        MethodNode readRaw = requireMethod(cn, "readRaw", "(Lnet/minecraft/world/level/ChunkPos;)[B");
        MethodNode writeRaw = requireMethod(cn, "writeRaw", "(Lnet/minecraft/world/level/ChunkPos;[B)V");

        // Add bounded ArrayBlockingQueue pools (capacity 4 each)
        cn.fields.add(new FieldNode(
            ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
            "oalgo$deflaterPool", "L" + ABQ + ";", null, null
        ));
        cn.fields.add(new FieldNode(
            ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
            "oalgo$inflaterPool", "L" + ABQ + ";", null, null
        ));

        // private static Deflater oalgo$borrowDeflater()
        {
            MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$borrowDeflater", "()L" + DEFLATER + ";", null, null);
            InsnList il = m.instructions;
            LabelNode lNew = new LabelNode();
            il.add(new FieldInsnNode(GETSTATIC, JM_CHUNK, "oalgo$deflaterPool", "L" + ABQ + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ABQ, "poll", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, DEFLATER));
            il.add(new VarInsnNode(ASTORE, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lNew));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DEFLATER, "reset", "()V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ARETURN));
            il.add(lNew);
            il.add(ffull(new Object[]{DEFLATER}));
            il.add(new TypeInsnNode(NEW, DEFLATER));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, DEFLATER, "<init>", "()V", false));
            il.add(new InsnNode(ARETURN));
            cn.methods.add(m);
        }

        // private static void oalgo$returnDeflater(Deflater d)
        {
            MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$returnDeflater", "(L" + DEFLATER + ";)V", null, null);
            InsnList il = m.instructions;
            LabelNode lEnd = new LabelNode();
            LabelNode lTryS = new LabelNode(), lTryE = new LabelNode(), lCatch = new LabelNode();
            LabelNode lEndDef = new LabelNode(), lC2S = new LabelNode(), lC2E = new LabelNode(), lC2C = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lEnd));
            il.add(lTryS);
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DEFLATER, "reset", "()V", false));
            il.add(new FieldInsnNode(GETSTATIC, JM_CHUNK, "oalgo$deflaterPool", "L" + ABQ + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ABQ, "offer", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(IFEQ, lEndDef));
            il.add(lTryE);
            il.add(new InsnNode(RETURN));
            il.add(lEndDef);
            il.add(ffull(new Object[]{DEFLATER}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DEFLATER, "end", "()V", false));
            il.add(new JumpInsnNode(GOTO, lEnd));
            il.add(lCatch);
            il.add(ffull(new Object[]{DEFLATER}, THROWABLE));
            il.add(new InsnNode(POP));
            il.add(lC2S);
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DEFLATER, "end", "()V", false));
            il.add(lC2E);
            il.add(new JumpInsnNode(GOTO, lEnd));
            il.add(lC2C);
            il.add(ffull(new Object[]{DEFLATER}, THROWABLE));
            il.add(new InsnNode(POP));
            il.add(lEnd);
            il.add(ffull(new Object[]{DEFLATER}));
            il.add(new InsnNode(RETURN));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lEndDef, lCatch, THROWABLE));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lC2S, lC2E, lC2C, THROWABLE));
            cn.methods.add(m);
        }

        // private static Inflater oalgo$borrowInflater()
        {
            MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$borrowInflater", "()L" + INFLATER + ";", null, null);
            InsnList il = m.instructions;
            LabelNode lNew = new LabelNode();
            il.add(new FieldInsnNode(GETSTATIC, JM_CHUNK, "oalgo$inflaterPool", "L" + ABQ + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ABQ, "poll", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, INFLATER));
            il.add(new VarInsnNode(ASTORE, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lNew));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, INFLATER, "reset", "()V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ARETURN));
            il.add(lNew);
            il.add(ffull(new Object[]{INFLATER}));
            il.add(new TypeInsnNode(NEW, INFLATER));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, INFLATER, "<init>", "()V", false));
            il.add(new InsnNode(ARETURN));
            cn.methods.add(m);
        }

        // private static void oalgo$returnInflater(Inflater i)
        {
            MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$returnInflater", "(L" + INFLATER + ";)V", null, null);
            InsnList il = m.instructions;
            LabelNode lEnd = new LabelNode();
            LabelNode lTryS = new LabelNode(), lEndInf = new LabelNode(), lCatch = new LabelNode();
            LabelNode lC2S = new LabelNode(), lC2E = new LabelNode(), lC2C = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lEnd));
            il.add(lTryS);
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, INFLATER, "reset", "()V", false));
            il.add(new FieldInsnNode(GETSTATIC, JM_CHUNK, "oalgo$inflaterPool", "L" + ABQ + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ABQ, "offer", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(IFEQ, lEndInf));
            il.add(new InsnNode(RETURN));
            il.add(lEndInf);
            il.add(ffull(new Object[]{INFLATER}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, INFLATER, "end", "()V", false));
            il.add(new JumpInsnNode(GOTO, lEnd));
            il.add(lCatch);
            il.add(ffull(new Object[]{INFLATER}, THROWABLE));
            il.add(new InsnNode(POP));
            il.add(lC2S);
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, INFLATER, "end", "()V", false));
            il.add(lC2E);
            il.add(new JumpInsnNode(GOTO, lEnd));
            il.add(lC2C);
            il.add(ffull(new Object[]{INFLATER}, THROWABLE));
            il.add(new InsnNode(POP));
            il.add(lEnd);
            il.add(ffull(new Object[]{INFLATER}));
            il.add(new InsnNode(RETURN));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lEndInf, lCatch, THROWABLE));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lC2S, lC2E, lC2C, THROWABLE));
            cn.methods.add(m);
        }

        // private static byte[] oalgo$inflate(ByteBuffer buf) throws IOException
        {
            MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$inflate", "(L" + BYTE_BUF + ";)[B", null, new String[]{"java/io/IOException"});
            // locals: 0=buf, 1=inf, 2=iis, 3=out, 4=ex
            InsnList il = m.instructions;
            LabelNode lOuterS = new LabelNode(), lOuterE = new LabelNode(), lOuterC = new LabelNode();
            LabelNode lInnerS = new LabelNode(), lInnerE = new LabelNode(), lInnerC = new LabelNode();
            il.add(new MethodInsnNode(INVOKESTATIC, JM_CHUNK, "oalgo$borrowInflater", "()L" + INFLATER + ";", false));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(lOuterS);
            il.add(new TypeInsnNode(NEW, INF_IN));
            il.add(new InsnNode(DUP));
            il.add(new TypeInsnNode(NEW, BAIS));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_BUF, "array", "()[B", false));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_BUF, "limit", "()I", false));
            il.add(new MethodInsnNode(INVOKESPECIAL, BAIS, "<init>", "([BII)V", false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESPECIAL, INF_IN, "<init>", "(Ljava/io/InputStream;L" + INFLATER + ";)V", false));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(lInnerS);
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, INF_IN, "readAllBytes", "()[B", false));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(lInnerE);
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, INF_IN, "close", "()V", false));
            il.add(lOuterE);
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESTATIC, JM_CHUNK, "oalgo$returnInflater", "(L" + INFLATER + ";)V", false));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(ARETURN));

            il.add(lInnerC);
            il.add(ffull(new Object[]{BYTE_BUF, INFLATER, INF_IN}, THROWABLE));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, INF_IN, "close", "()V", false));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ATHROW));

            il.add(lOuterC);
            il.add(ffull(new Object[]{BYTE_BUF, INFLATER}, THROWABLE));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESTATIC, JM_CHUNK, "oalgo$returnInflater", "(L" + INFLATER + ";)V", false));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ATHROW));

            m.tryCatchBlocks.add(new TryCatchBlockNode(lInnerS, lInnerE, lInnerC, null));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lOuterS, lOuterE, lOuterC, null));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lInnerC, lOuterC, lOuterC, null));
            cn.methods.add(m);
        }

        // private static byte[] oalgo$deflate(byte[] data) throws IOException
        {
            MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$deflate", "([B)[B", null, new String[]{"java/io/IOException"});
            // locals: 0=data, 1=baos, 2=def, 3=dos, 4=ex
            InsnList il = m.instructions;
            LabelNode lOuterS = new LabelNode(), lOuterE = new LabelNode(), lOuterC = new LabelNode();
            LabelNode lInnerS = new LabelNode(), lInnerE = new LabelNode(), lInnerC = new LabelNode();
            il.add(new TypeInsnNode(NEW, BAOS));
            il.add(new InsnNode(DUP));
            il.add(new IntInsnNode(BIPUSH, 64));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new InsnNode(ICONST_2));
            il.add(new InsnNode(IDIV));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
            il.add(new MethodInsnNode(INVOKESPECIAL, BAOS, "<init>", "(I)V", false));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new MethodInsnNode(INVOKESTATIC, JM_CHUNK, "oalgo$borrowDeflater", "()L" + DEFLATER + ";", false));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(lOuterS);
            il.add(new TypeInsnNode(NEW, DEF_OUT));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKESPECIAL, DEF_OUT, "<init>", "(Ljava/io/OutputStream;L" + DEFLATER + ";)V", false));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(lInnerS);
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DEF_OUT, "write", "([B)V", false));
            il.add(lInnerE);
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DEF_OUT, "close", "()V", false));
            il.add(lOuterE);
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKESTATIC, JM_CHUNK, "oalgo$returnDeflater", "(L" + DEFLATER + ";)V", false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BAOS, "toByteArray", "()[B", false));
            il.add(new InsnNode(ARETURN));

            il.add(lInnerC);
            il.add(ffull(new Object[]{"[B", BAOS, DEFLATER, DEF_OUT}, THROWABLE));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DEF_OUT, "close", "()V", false));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ATHROW));

            il.add(lOuterC);
            il.add(ffull(new Object[]{"[B", BAOS, DEFLATER}, THROWABLE));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKESTATIC, JM_CHUNK, "oalgo$returnDeflater", "(L" + DEFLATER + ";)V", false));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ATHROW));

            m.tryCatchBlocks.add(new TryCatchBlockNode(lInnerS, lInnerE, lInnerC, null));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lOuterS, lOuterE, lOuterC, null));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lInnerC, lOuterC, lOuterC, null));
            cn.methods.add(m);
        }

        // public static void oalgo$clearZlibPools()
        {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "oalgo$clearZlibPools", "()V", null, null);
            InsnList il = m.instructions;
            LabelNode lDLoop = new LabelNode(), lILoop = new LabelNode(), lDone = new LabelNode();
            LabelNode lDTryS = new LabelNode(), lDTryE = new LabelNode(), lDCatch = new LabelNode();
            LabelNode lITryS = new LabelNode(), lITryE = new LabelNode(), lICatch = new LabelNode();

            il.add(lDLoop);
            il.add(ffull(new Object[]{}));
            il.add(new FieldInsnNode(GETSTATIC, JM_CHUNK, "oalgo$deflaterPool", "L" + ABQ + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ABQ, "poll", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, DEFLATER));
            il.add(new VarInsnNode(ASTORE, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lILoop));
            il.add(lDTryS);
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DEFLATER, "end", "()V", false));
            il.add(lDTryE);
            il.add(new JumpInsnNode(GOTO, lDLoop));
            il.add(lDCatch);
            il.add(ffull(new Object[]{DEFLATER}, THROWABLE));
            il.add(new InsnNode(POP));
            il.add(new JumpInsnNode(GOTO, lDLoop));

            il.add(lILoop);
            il.add(ffull(new Object[]{}));
            il.add(new FieldInsnNode(GETSTATIC, JM_CHUNK, "oalgo$inflaterPool", "L" + ABQ + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ABQ, "poll", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, INFLATER));
            il.add(new VarInsnNode(ASTORE, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lDone));
            il.add(lITryS);
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, INFLATER, "end", "()V", false));
            il.add(lITryE);
            il.add(new JumpInsnNode(GOTO, lILoop));
            il.add(lICatch);
            il.add(ffull(new Object[]{INFLATER}, THROWABLE));
            il.add(new InsnNode(POP));
            il.add(new JumpInsnNode(GOTO, lILoop));

            il.add(lDone);
            il.add(ffull(new Object[]{}));
            il.add(new InsnNode(RETURN));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lDTryS, lDTryE, lDCatch, THROWABLE));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lITryS, lITryE, lICatch, THROWABLE));
            cn.methods.add(m);
        }

        // Rewrite readRaw tail starting at `getstatic LOCAL_INFLATER` -> `aload 5; invokestatic oalgo$inflate; areturn`
        FieldInsnNode getInf = null;
        for (AbstractInsnNode n = readRaw.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC
                    && JM_CHUNK.equals(fi.owner) && "LOCAL_INFLATER".equals(fi.name)) {
                getInf = fi;
                break;
            }
        }
        if (getInf == null) {
            throw new IllegalStateException("Missing LOCAL_INFLATER in JMChunkFile.readRaw");
        }
        InsnList readRep = new InsnList();
        readRep.add(new VarInsnNode(ALOAD, 5));
        readRep.add(new MethodInsnNode(INVOKESTATIC, JM_CHUNK, "oalgo$inflate", "(L" + BYTE_BUF + ";)[B", false));
        readRep.add(new InsnNode(ARETURN));
        readRaw.instructions.insertBefore(getInf, readRep);
        for (AbstractInsnNode cur = getInf; cur != null; ) {
            AbstractInsnNode nxt = cur.getNext();
            readRaw.instructions.remove(cur);
            cur = nxt;
        }
        readRaw.tryCatchBlocks.clear();
        readRaw.localVariables = null;

        // Rewrite writeRaw head up through `invokevirtual ByteArrayOutputStream.toByteArray()[B; astore 5`
        // -> `aconst_null; astore 3; aconst_null; astore 4; aload 2; invokestatic oalgo$deflate([B)[B; astore 5`
        // (Storing null in locals 3 & 4 keeps existing F_FULL frame at pc 156 100% valid!)
        VarInsnNode storeCompressed = null;
        for (AbstractInsnNode n = writeRaw.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && BAOS.equals(mi.owner) && "toByteArray".equals(mi.name)) {
                AbstractInsnNode st = nextReal(mi.getNext());
                if (st instanceof VarInsnNode vi && vi.getOpcode() == ASTORE && vi.var == 5) {
                    storeCompressed = vi;
                    break;
                }
            }
        }
        if (storeCompressed == null) {
            throw new IllegalStateException("Missing toByteArray() -> astore 5 in JMChunkFile.writeRaw");
        }
        InsnList writeRep = new InsnList();
        writeRep.add(new InsnNode(ACONST_NULL));
        writeRep.add(new VarInsnNode(ASTORE, 3));
        writeRep.add(new InsnNode(ACONST_NULL));
        writeRep.add(new VarInsnNode(ASTORE, 4));
        writeRep.add(new VarInsnNode(ALOAD, 2));
        writeRep.add(new MethodInsnNode(INVOKESTATIC, JM_CHUNK, "oalgo$deflate", "([B)[B", false));
        writeRep.add(new VarInsnNode(ASTORE, 5));
        writeRaw.instructions.insert(storeCompressed, writeRep);
        for (AbstractInsnNode cur = writeRaw.instructions.getFirst(); cur != null; ) {
            AbstractInsnNode nxt = cur.getNext();
            writeRaw.instructions.remove(cur);
            if (cur == storeCompressed) break;
            cur = nxt;
        }
        writeRaw.tryCatchBlocks.clear();
        writeRaw.localVariables = null;

        // Register common (client + dedicated-server safe) LevelEvent.Unload listener in <clinit>
        {
            MethodNode onUnl = new MethodNode(
                ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$onLevelUnload", "(L" + LEVEL_UNLOAD + ";)V", null, null
            );
            onUnl.instructions.add(new MethodInsnNode(INVOKESTATIC, JM_CHUNK, "oalgo$clearZlibPools", "()V", false));
            onUnl.instructions.add(new InsnNode(RETURN));
            cn.methods.add(onUnl);

            MethodNode regUnl = new MethodNode(
                ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$registerUnloadHook", "()V", null, null
            );
            InsnList ril = regUnl.instructions;
            LabelNode lTryS = new LabelNode(), lTryE = new LabelNode(), lCatch = new LabelNode(), lRet = new LabelNode();
            ril.add(lTryS);
            ril.add(new FieldInsnNode(GETSTATIC, NEOFORGE, "EVENT_BUS", "L" + EVENT_BUS + ";"));
            ril.add(new VarInsnNode(ASTORE, 0));
            ril.add(new VarInsnNode(ALOAD, 0));
            ril.add(new JumpInsnNode(IFNULL, lTryE));
            ril.add(new VarInsnNode(ALOAD, 0));
            ril.add(new LdcInsnNode(Type.getObjectType(LEVEL_UNLOAD)));
            ril.add(consumerLambda(JM_CHUNK, "oalgo$onLevelUnload", LEVEL_UNLOAD));
            ril.add(new MethodInsnNode(INVOKEINTERFACE, EVENT_BUS, "addListener",
                "(Ljava/lang/Class;Ljava/util/function/Consumer;)V", true));
            ril.add(lTryE);
            ril.add(ffull(new Object[]{}));
            ril.add(new JumpInsnNode(GOTO, lRet));
            ril.add(lCatch);
            ril.add(ffull(new Object[]{}, THROWABLE));
            ril.add(new InsnNode(POP));
            ril.add(lRet);
            ril.add(ffull(new Object[]{}));
            ril.add(new InsnNode(RETURN));
            regUnl.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, THROWABLE));
            cn.methods.add(regUnl);
        }

        InsnList clAdd = new InsnList();
        clAdd.add(new TypeInsnNode(NEW, ABQ));
        clAdd.add(new InsnNode(DUP));
        clAdd.add(new InsnNode(ICONST_4));
        clAdd.add(new MethodInsnNode(INVOKESPECIAL, ABQ, "<init>", "(I)V", false));
        clAdd.add(new FieldInsnNode(PUTSTATIC, JM_CHUNK, "oalgo$deflaterPool", "L" + ABQ + ";"));
        clAdd.add(new TypeInsnNode(NEW, ABQ));
        clAdd.add(new InsnNode(DUP));
        clAdd.add(new InsnNode(ICONST_4));
        clAdd.add(new MethodInsnNode(INVOKESPECIAL, ABQ, "<init>", "(I)V", false));
        clAdd.add(new FieldInsnNode(PUTSTATIC, JM_CHUNK, "oalgo$inflaterPool", "L" + ABQ + ";"));
        clAdd.add(new MethodInsnNode(INVOKESTATIC, JM_CHUNK, "oalgo$registerUnloadHook", "()V", false));
        clinit.instructions.insertBefore(requireLastReturn(clinit), clAdd);

        addMarker(cn);
        return true;
    }

    // =========================================================================
    // 6C. JourneyMap: ReflectionHelper (C5 — eliminate 545 CNFE/136s on Render thread!)
    // =========================================================================

    private static boolean patchReflectionHelper(ClassNode cn) {
        if (!JM_REFLECT.equals(cn.name)) {
            throw new IllegalStateException("Expected " + JM_REFLECT + ", got " + cn.name);
        }
        if (hasField(cn, MARKER)) {
            requireMethod(cn, "oalgo$resolveClass", "(Ljava/lang/String;)Ljava/lang/Class;");
            return false;
        }
        MethodNode isInst = requireMethod(cn, "isInstanceOf", "(Ljava/lang/Object;[Ljava/lang/String;)Z");
        MethodNode getClasses = requireMethod(cn, "getClasses", "([Ljava/lang/String;)Ljava/util/List;");

        cn.fields.add(new FieldNode(
            ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
            "oalgo$classCache", "L" + CHM + ";", null, null
        ));

        MethodNode clinit = ensureClinit(cn);
        InsnList clAdd = new InsnList();
        clAdd.add(new TypeInsnNode(NEW, CHM));
        clAdd.add(new InsnNode(DUP));
        clAdd.add(new MethodInsnNode(INVOKESPECIAL, CHM, "<init>", "()V", false));
        clAdd.add(new FieldInsnNode(PUTSTATIC, JM_REFLECT, "oalgo$classCache", "L" + CHM + ";"));
        clinit.instructions.insertBefore(requireLastReturn(clinit), clAdd);

        // private static Class<?> oalgo$resolveClass(String name)
        // Positive cache -> Class<?>; Negative cache -> Void.TYPE (cannot ever be returned by Class.forName!)
        {
            MethodNode m = new MethodNode(
                ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$resolveClass", "(Ljava/lang/String;)Ljava/lang/Class;", null, null
            );
            // locals: 0=name, 1=cached, 2=resolved
            InsnList il = m.instructions;
            LabelNode lNonNull = new LabelNode(), lMiss = new LabelNode();
            LabelNode lTryS = new LabelNode(), lTryE = new LabelNode(), lCatch = new LabelNode();
            LabelNode lRetResolved = new LabelNode(), lRetNull = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNONNULL, lNonNull));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));

            il.add(lNonNull);
            il.add(ffull(new Object[]{STR}));
            il.add(new FieldInsnNode(GETSTATIC, JM_REFLECT, "oalgo$classCache", "L" + CHM + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, CLS));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lMiss));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(GETSTATIC, "java/lang/Void", "TYPE", "Ljava/lang/Class;"));
            il.add(new JumpInsnNode(IF_ACMPEQ, lRetNull));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));

            il.add(lMiss);
            il.add(ffull(new Object[]{STR, CLS}));
            il.add(lTryS);
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESTATIC, CLS, "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(lTryE);
            il.add(new FieldInsnNode(GETSTATIC, JM_REFLECT, "oalgo$classCache", "L" + CHM + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "size", "()I", false));
            addIntConst(il, 4096);
            il.add(new JumpInsnNode(IF_ICMPGE, lRetResolved));
            il.add(new FieldInsnNode(GETSTATIC, JM_REFLECT, "oalgo$classCache", "L" + CHM + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "putIfAbsent",
                "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(POP));

            il.add(lRetResolved);
            il.add(ffull(new Object[]{STR, CLS, CLS}));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ARETURN));

            il.add(lCatch);
            il.add(ffull(new Object[]{STR, CLS}, THROWABLE));
            il.add(new InsnNode(POP));
            il.add(new FieldInsnNode(GETSTATIC, JM_REFLECT, "oalgo$classCache", "L" + CHM + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "size", "()I", false));
            addIntConst(il, 4096);
            il.add(new JumpInsnNode(IF_ICMPGE, lRetNull));
            il.add(new FieldInsnNode(GETSTATIC, JM_REFLECT, "oalgo$classCache", "L" + CHM + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETSTATIC, "java/lang/Void", "TYPE", "Ljava/lang/Class;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "putIfAbsent",
                "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(POP));

            il.add(lRetNull);
            il.add(ffull(new Object[]{STR, CLS}));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));

            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, THROWABLE));
            cn.methods.add(m);
        }

        // Rewrite isInstanceOf(Object obj, String... names)
        isInst.instructions.clear();
        isInst.tryCatchBlocks.clear();
        isInst.localVariables = null;
        {
            // locals: 0=obj, 1=names, 2=len, 3=i, 4=cls
            InsnList il = isInst.instructions;
            LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lFalse = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lFalse));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lFalse));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new VarInsnNode(ISTORE, 2));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 3));

            il.add(lLoop);
            il.add(ffull(new Object[]{OBJ, "[Ljava/lang/String;", INTEGER, INTEGER}));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IF_ICMPGE, lFalse));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(AALOAD));
            il.add(new MethodInsnNode(INVOKESTATIC, JM_REFLECT, "oalgo$resolveClass",
                "(Ljava/lang/String;)Ljava/lang/Class;", false));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new JumpInsnNode(IFNULL, lNext));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CLS, "isInstance", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(IFEQ, lNext));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));

            il.add(lNext);
            il.add(ffull(new Object[]{OBJ, "[Ljava/lang/String;", INTEGER, INTEGER, CLS}));
            il.add(new IincInsnNode(3, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lFalse);
            il.add(ffull(new Object[]{OBJ, "[Ljava/lang/String;"}));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
        }

        // Rewrite getClasses(String... names) to also use oalgo$resolveClass
        getClasses.instructions.clear();
        getClasses.tryCatchBlocks.clear();
        getClasses.localVariables = null;
        {
            // locals: 0=names, 1=list, 2=len, 3=i, 4=cls
            InsnList il = getClasses.instructions;
            LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
            il.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lDone));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new VarInsnNode(ISTORE, 2));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 3));

            il.add(lLoop);
            il.add(ffull(new Object[]{"[Ljava/lang/String;", "java/util/ArrayList", INTEGER, INTEGER}));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IF_ICMPGE, lDone));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(AALOAD));
            il.add(new MethodInsnNode(INVOKESTATIC, JM_REFLECT, "oalgo$resolveClass",
                "(Ljava/lang/String;)Ljava/lang/Class;", false));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new JumpInsnNode(IFNULL, lNext));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(POP));

            il.add(lNext);
            il.add(ffull(new Object[]{"[Ljava/lang/String;", "java/util/ArrayList", INTEGER, INTEGER, CLS}));
            il.add(new IincInsnNode(3, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lDone);
            il.add(ffull(new Object[]{"[Ljava/lang/String;", "java/util/ArrayList"}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));
        }

        addMarker(cn);
        return true;
    }

    // =========================================================================
    // Verification & Dispatch
    // =========================================================================

    private static void verifyBytecode(byte[] bytes) {
        int major = ((bytes[6] & 0xFF) << 8) | (bytes[7] & 0xFF);
        if (major > MAX_MAJOR) {
            throw new IllegalStateException("Class major version " + major + " exceeds Java 25 (" + MAX_MAJOR + ")");
        }
        ClassNode vcn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        Set<String> fseen = new HashSet<>();
        for (FieldNode f : vcn.fields) {
            if (!fseen.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field in " + vcn.name + ": " + f.name + ":" + f.desc);
            }
        }
        Set<String> mseen = new HashSet<>();
        for (MethodNode m : vcn.methods) {
            if (!mseen.add(m.name + m.desc)) {
                throw new IllegalStateException("Duplicate method in " + vcn.name + ": " + m.name + m.desc);
            }
        }
        for (MethodNode m : vcn.methods) {
            if ((m.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vcn.name, m);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on "
                    + vcn.name + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
    }

    private static boolean dispatch(String mode, ClassNode cn) {
        return switch (mode) {
            case "ae2_net" -> patchAe2Render(
                cn, AE2_NET,
                "(Lcom/glodblock/github/ae2netanalyser/common/me/AnalyserMode;Lcom/glodblock/github/ae2netanalyser/common/me/NetworkData;)V",
                "currentAnalyser"
            );
            case "ae2_prof" -> patchAe2Render(
                cn, AE2_PROF,
                "(Ljava/util/function/DoublePredicate;Lnet/minecraft/resources/ResourceKey;Lcom/glodblock/github/ae2netanalyser/common/me/ticker/ProfileData;)V",
                "currentProfiler"
            );
            case "ac_cavemap" -> patchCaveMapRenderer(cn);
            case "ac_citadel" -> patchCitadelTextureManager(cn);
            case "ac_holo" -> patchHologramProjector(cn);
            case "tp_avaritia" -> patchAvaritiaTextureUtils(cn);
            case "etf_utils2" -> patchEtfUtils2(cn);
            case "etf_mgr" -> patchEtfManager(cn);
            case "iss_statue" -> patchStatueTextureManager(cn);
            case "iss_magic" -> patchClientMagicData(cn);
            case "jm_ignskin" -> patchIgnSkin(cn);
            case "jm_chunkfile" -> patchJmChunkFile(cn);
            case "jm_reflect" -> patchReflectionHelper(cn);
            default -> throw new IllegalArgumentException("Unknown mode: " + mode);
        };
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: PatchGpuNativeLeaks264 <check|apply> <spec.tsv>");
            System.exit(2);
        }
        boolean applyMode = "apply".equals(args[0]);
        if (!applyMode && !"check".equals(args[0])) {
            System.err.println("Invalid action: " + args[0]);
            System.exit(2);
        }
        int pending = 0;
        int patched = 0;
        for (String line : Files.readAllLines(Path.of(args[1]))) {
            String trimmed = line.trim();
            if (trimmed.isEmpty()) continue;
            String[] parts = trimmed.split("\t");
            if (parts.length != 3) {
                throw new IllegalArgumentException("Malformed spec line: " + line);
            }
            String mode = parts[0];
            Path inPath = Path.of(parts[1]);
            Path outPath = Path.of(parts[2]);

            byte[] raw = Files.readAllBytes(inPath);
            ClassReader cr = new ClassReader(raw);
            ClassNode cn = new ClassNode();
            cr.accept(cn, 0);

            boolean changed = dispatch(mode, cn);
            if (!changed) {
                System.out.println("ALREADY_PATCHED " + mode + " " + cn.name);
                continue;
            }
            if (!applyMode) {
                System.out.println("PENDING " + mode + " " + cn.name);
                pending++;
                continue;
            }
            ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] outBytes = cw.toByteArray();
            verifyBytecode(outBytes);
            Files.write(outPath, outBytes);
            System.out.println("PATCHED " + mode + " " + cn.name);
            patched++;
        }
        if (!applyMode) {
            if (pending > 0) {
                System.out.println("CHECK_PENDING=" + pending);
                System.exit(1);
            }
            System.out.println("CHECK_OK");
        } else {
            System.out.println("PATCHED_COUNT=" + patched);
        }
    }
}
"""


def resolve_target_jars(inputs: list[Path]) -> list[tuple[str, Path]]:
    """Resolve input dirs/jars into deterministic ordered (canonical_name, path) pairs."""
    resolved: dict[str, Path] = {}
    for inp in inputs:
        if inp.is_dir():
            for jar_name in JAR_TARGETS:
                cand = inp / jar_name
                if not cand.is_file():
                    raise FileNotFoundError(f"Missing target JAR in {inp}: {jar_name}")
                resolved[jar_name] = cand
        elif inp.is_file():
            if inp.name not in JAR_TARGETS:
                raise ValueError(f"Unsupported JAR for this patcher: {inp.name}")
            resolved[inp.name] = inp
        else:
            raise FileNotFoundError(f"Target not found: {inp}")
    if not resolved:
        raise FileNotFoundError("No target JARs resolved")
    return [(name, resolved[name]) for name in JAR_TARGETS if name in resolved]


def rewrite_jar_deterministic(jar_path: Path, replacements: dict[str, bytes]) -> int:
    """Atomically rewrite jar, stripping signatures and keeping ZIP_STORED on dirs & JiJ JARs."""
    tmp_path = jar_path.with_name(jar_path.name + ".oalgo_tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    stripped = 0
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(
                tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True
            ) as zout:
                for info in zin.infolist():
                    fn = info.filename
                    if is_signature_entry(fn):
                        stripped += 1
                        continue
                    if fn in seen:
                        raise ValueError(f"Duplicate ZIP entry in {jar_path.name}: {fn}")
                    seen.add(fn)
                    new_data = replacements.get(fn)
                    data = zin.read(fn) if new_data is None else new_data
                    fn_low = fn.lower()
                    is_jij = fn_low.startswith(("meta-inf/jarjar/", "meta-inf/jars/")) and fn_low.endswith(".jar")
                    out_info = zipfile.ZipInfo(
                        fn, date_time=info.date_time if new_data is None else FIXED_ZIP_TIME
                    )
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = b""
                    if info.is_dir() or is_jij or info.compress_type == zipfile.ZIP_STORED:
                        out_info.compress_type = zipfile.ZIP_STORED
                        out_info.file_size = len(data)
                        out_info.compress_size = len(data)
                        out_info.CRC = zlib.crc32(data) & 0xFFFFFFFF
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
    return stripped


def compile_java_patcher(work_dir: Path, asm_dir: str | None) -> tuple[str, str]:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    src = work_dir / "PatchGpuNativeLeaks264.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8", newline="\n")
    classes = work_dir / "classes"
    classes.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(
        [javac, "-encoding", "UTF-8", "-cp", asm_cp, "-d", str(classes), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")
    return java, f"{classes}{os.pathsep}{asm_cp}"


def process_jar(
    jar_name: str, jar_path: Path, apply_mode: bool, java: str, cp: str, job_dir: Path
) -> int:
    in_dir = job_dir / "in"
    out_dir = job_dir / "out"
    in_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    targets = JAR_TARGETS[jar_name]
    extracted: list[tuple[str, str, Path]] = []
    spec_lines: list[str] = []

    with zipfile.ZipFile(jar_path, "r") as zf:
        for mode, cls_entry in targets:
            try:
                raw = zf.read(cls_entry)
            except KeyError as exc:
                raise KeyError(f"Missing {cls_entry} in {jar_path.name}") from exc
            safe = f"{mode}.class"
            in_p = in_dir / safe
            out_p = out_dir / safe
            in_p.write_bytes(raw)
            spec_lines.append(f"{mode}\t{in_p}\t{out_p}")
            extracted.append((mode, cls_entry, out_p))

    spec_file = job_dir / "spec.tsv"
    spec_file.write_text("\n".join(spec_lines) + "\n", encoding="utf-8", newline="\n")

    action = "apply" if apply_mode else "check"
    res = subprocess.run(
        [java, "-cp", cp, "PatchGpuNativeLeaks264", action, str(spec_file)],
        capture_output=True,
        text=True,
    )
    if res.stdout:
        for line in res.stdout.splitlines():
            print(f"[{jar_name}] {line}")
    if res.stderr:
        for line in res.stderr.splitlines():
            print(f"[{jar_name}] {line}", file=sys.stderr)

    if not apply_mode:
        return res.returncode
    if res.returncode != 0:
        raise RuntimeError(f"ASM patcher failed for {jar_name} (rc={res.returncode})")

    replacements = {
        cls_entry: out_p.read_bytes()
        for _mode, cls_entry, out_p in extracted
        if out_p.is_file()
    }
    if not replacements:
        print(f"[{jar_name}] ALREADY_UP_TO_DATE")
        return 0

    before = sha256_file(jar_path)
    stripped = rewrite_jar_deterministic(jar_path, replacements)
    after = sha256_file(jar_path)
    print(
        f"[{jar_name}] REWRITTEN sha256 {before[:16]} -> {after[:16]} "
        f"(classes={len(replacements)}, stripped_sigs={stripped})"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", action="store_true", help="Exit 0 if all patched, 1 if pending, 2 on error")
    grp.add_argument("--apply", action="store_true", help="Apply patches atomically (idempotent)")
    ap.add_argument("--mods", type=Path, help="Mods directory containing the 6 target JARs")
    ap.add_argument("--jar", type=Path, action="append", default=[], help="Direct path(s) to target JAR(s)")
    ap.add_argument("--asm-dir", type=str, default=None, help="Optional folder containing OW2 ASM 9 jars")
    ap.add_argument("targets", nargs="*", type=Path, help="Optional target JAR file(s) or mods dir(s)")
    args = ap.parse_args(argv)

    inputs: list[Path] = []
    if args.mods is not None:
        inputs.append(args.mods)
    inputs.extend(args.jar)
    inputs.extend(args.targets)
    if not inputs:
        ap.error("Specify --mods <dir>, --jar <file>, or at least one target jar/directory.")

    try:
        jar_pairs = resolve_target_jars(inputs)
        with tempfile.TemporaryDirectory(prefix="patch_gpu_native_leaks_") as td:
            work_dir = Path(td)
            java, cp = compile_java_patcher(work_dir, args.asm_dir)
            worst_rc = 0
            for idx, (jar_name, jar_path) in enumerate(jar_pairs):
                job_dir = work_dir / f"job_{idx}"
                job_dir.mkdir(parents=True, exist_ok=True)
                rc = process_jar(jar_name, jar_path, args.apply, java, cp, job_dir)
                if rc == 1 and worst_rc == 0:
                    worst_rc = 1
                elif rc not in (0, 1):
                    return 2
            return worst_rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
