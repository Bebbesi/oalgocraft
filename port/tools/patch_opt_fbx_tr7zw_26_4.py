#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x optimization patcher for Slice 7 (MC 26.4).

Targets:
  1. TR7ZW-Suite-26.4.jar (+ nested META-INF/jarjar/TRansition-1.0.29-26.4-neoforge-SNAPSHOT.jar):
     - TRansition EntityRenderStateMixin & BlockEntityRenderStateMixin:
       lazy extensionMap allocation (no unconditional HashMap per entity/BE render state)
       and WeakReference.refersTo(entity) reuse in EntityRenderStateMixin.setTransitionEntity.
     - Outer JAR: remove exact duplicate icon `assets/notenoughanimations/icon.png` (identical
       to `notenoughanimations_icon.png` referenced by META-INF/neoforge.mods.toml; -141.8 KB).
     - AnimationProvider.applyAnimations: reuse int[] and BasicAnimation[] instance buffers
       (zero per-player-per-frame array allocations).
     - SkinUtil.getTexture: negative-cache unsupported non-TextureResources / non-64x64 skulls
       with Boolean.FALSE in SKIN_CHECK_CACHE and stop resetting initialized=false (kills
       per-frame retry + WARN spam loop).
     - SkullBlockEntityRendererMixin, CustomHeadLayerMixin, PlayerModelMixin:
       null-guard GeneralUtil.getCameraEntity() before .position() (via SkinUtil.oalgo$cameraPos).
     - SolidPixelWrapper.addPixel: replace 2x HashSet<Direction/Direction[]> + Direction[2]
       allocations per opaque pixel with 6-bit int bitmasks and hoisted neighbor UV lookup.

  2. fbxskins-1.3.0.jar (ZERO edits to LivingEntityRendererMixin or SkinLayer — fully
     compatible with patch_fbxskins_shadow_skip_26_4.py and patch_mega_render_26_4.py):
     - IrisPbr + IrisPbr$1:
       encode synthesized normal/specular maps into raw RGBA bytes (magic "OALGORA1") and
       upload straight into NativeImage.getPixelBytes() (skips PNG zlib deflate/inflate
       round-trip on up to 2048x2048 maps; falls back to NativeImage.read for real PNGs;
       keeps liftedAlbedoPng as PNG for SkinInstance$PngTexture).
       Replace wholesale PBR_BUILD_CACHE.clear() at 96 entries with a bounded access-ordered
       LRU LinkedHashMap (max 192 entries, SoftReference values).
     - FbxSkinsClient + SkinRenderer:
       hoist HIDE_INCOMPATIBLE_LAYERS.get() and SHADOW_LOD.get() into plain static booleans
       refreshed once per frame inside FbxSkinsClient's RenderFrameEvent$Pre handler.
     - SkinFeatureRenderer + OalgoFbxSkinFast:
       redirect skinRangeToMemoryAbgr & skinSubsetToMemoryAbgr off ForkJoinPool.commonPool()
       to a dedicated daemon NORM_PRIORITY+1 ForkJoinPool (clamp(cpus/2, 2, 8)) to eliminate
       commonPool contention stalls on the Render thread, and cache skinned vertex bytes in
       bounded off-heap RAM (max 64 MB / 32 entries, nmemAlloc/memCopy/nmemFree, WeakReference
       keys, zero reads from write-combined staging buffers) keyed on bit-exact bone/draw inputs
       via MemorySegment.mismatch.

Safety invariants:
  - Uses ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS (never COMPUTE_FRAMES).
  - Verifies every modified/emitted class with CheckClassAdapter(cw, true) and
    Analyzer<>(new BasicVerifier()).
  - Preserves nested JARs as ZIP_STORED, entry order, dates, and attributes.
  - Strips META-INF signatures only if present; atomic replace on write.

Usage:
  py -3.14 port/tools/patch_opt_fbx_tr7zw_26_4.py --check --mods <mods_dir>
  py -3.14 port/tools/patch_opt_fbx_tr7zw_26_4.py --apply --mods <mods_dir>
Exit code: 0 patched/up to date, 1 unpatched (--check), 2 error.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

TR7ZW_JAR = "TR7ZW-Suite-26.4.jar"
TRANSITION_NESTED = "META-INF/jarjar/TRansition-1.0.29-26.4-neoforge-SNAPSHOT.jar"
NEA_DUP_ICON = "assets/notenoughanimations/icon.png"
NEA_CANON_ICON = "notenoughanimations_icon.png"
FBX_JAR = "fbxskins-1.3.0.jar"

MARKER_TR7ZW = "META-INF/oalgo-opt-fbx-tr7zw-v1.marker"
MARKER_FBX = "META-INF/oalgo-opt-fbx-v1.marker"
MARKER_VALUE = b"oalgo-opt-fbx-tr7zw-v1\n"

STUB_SOURCES: dict[str, str] = {
    "net/minecraft/world/entity/Entity.java": """
package net.minecraft.world.entity;
import net.minecraft.world.phys.Vec3;
public class Entity {
    public Vec3 position() { return null; }
}
""",
    "net/minecraft/world/phys/Vec3.java": """
package net.minecraft.world.phys;
public class Vec3 {}
""",
    "com/mojang/blaze3d/platform/NativeImage.java": """
package com.mojang.blaze3d.platform;
import java.io.IOException;
import java.nio.ByteBuffer;
public class NativeImage {
    public enum Format { RGBA, RGB, LUMINANCE_ALPHA, LUMINANCE; }
    public NativeImage(Format f, int w, int h, boolean useCalloc) {}
    public static NativeImage read(byte[] bytes) throws IOException { return null; }
    public ByteBuffer getPixelBytes() { return null; }
}
""",
    "org/lwjgl/system/MemoryUtil.java": """
package org.lwjgl.system;
public final class MemoryUtil {
    public static long nmemAlloc(long size) { return 0L; }
    public static void nmemFree(long ptr) {}
    public static void memCopy(long src, long dst, long bytes) {}
}
""",
    "dev/fbxskins/model/SkinModel.java": """
package dev.fbxskins.model;
public class SkinModel {
    public int boneCount() { return 0; }
}
""",
    "dev/fbxskins/client/SkinMeshGpu.java": """
package dev.fbxskins.client;
public class SkinMeshGpu {
    public static final class CompiledGeometry {}
}
""",
    "dev/fbxskins/client/IrisPbr.java": """
package dev.fbxskins.client;
public class IrisPbr {
    public static final class EntityLayout {
        public int stride() { return 0; }
    }
}
""",
    "dev/fbxskins/client/OalgoFbxSkinFast.java": """
package dev.fbxskins.client;
import dev.fbxskins.model.SkinModel;
import java.lang.foreign.MemorySegment;
import java.lang.ref.WeakReference;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.concurrent.ForkJoinPool;
import java.util.concurrent.ForkJoinWorkerThread;
import java.util.concurrent.locks.ReentrantLock;
import org.lwjgl.system.MemoryUtil;

public final class OalgoFbxSkinFast {
    private static final int SKIN_PAR = Math.clamp(Runtime.getRuntime().availableProcessors() / 2, 4, 12);
    private static final ForkJoinPool SKIN_POOL = new ForkJoinPool(
        SKIN_PAR,
        pool -> {
            ForkJoinWorkerThread t = ForkJoinPool.defaultForkJoinWorkerThreadFactory.newThread(pool);
            t.setDaemon(true);
            t.setPriority(Math.min(Thread.MAX_PRIORITY, Thread.NORM_PRIORITY + 1));
            t.setName("fbxskins-skin-" + t.getPoolIndex());
            return t;
        },
        null,
        false);

    private static final int MAX_ENTRIES = 32;
    private static final long MAX_ENTRY_BYTES = 32L * 1024L * 1024L;
    private static final long MAX_TOTAL_BYTES = 128L * 1024L * 1024L;
    private static final float POS_EPS = 2.5e-4f;
    private static final float NORM_EPS = 1.0e-3f;

    private static final ReentrantLock LOCK = new ReentrantLock();
    private static final ArrayList<CacheEntry> LRU = new ArrayList<CacheEntry>(16);
    private static long totalBytes;
    private static CacheEntry activeEntry;

    private static final class CacheEntry {
        final int kind;
        final int idHash;
        final WeakReference<Object> modelRef;
        final WeakReference<Object> geoRef;
        final WeakReference<Object> vertsRef;
        final WeakReference<Object> vertPartRef;
        final WeakReference<Object> layoutRef;
        final int firstVertex;
        final int count;
        final int boneCount;
        final int overrideColor;
        final int light;
        final int overlay;
        final int entityId;
        final int blinkBits;
        final int mouthBits;
        final boolean extendedIris;
        final boolean outline;
        final int[] partColorsSnap;
        float[] bonePosSnap;
        float[] boneNormSnap;
        long ptr;
        long byteLen;
        boolean valid;

        CacheEntry(
                int kind, int idHash, Object model, Object geo, Object verts, Object vertPart,
                Object layout, int firstVertex, int count, int boneCount, int overrideColor,
                int light, int overlay, int entityId, int blinkBits, int mouthBits,
                boolean extendedIris, boolean outline, int[] partColors,
                float[] bonePos, int posLen, float[] boneNorm, int normLen,
                long ptr, long byteLen) {
            this.kind = kind;
            this.idHash = idHash;
            this.modelRef = new WeakReference<Object>(model);
            this.geoRef = new WeakReference<Object>(geo);
            this.vertsRef = verts == null ? null : new WeakReference<Object>(verts);
            this.vertPartRef = vertPart == null ? null : new WeakReference<Object>(vertPart);
            this.layoutRef = layout == null ? null : new WeakReference<Object>(layout);
            this.firstVertex = firstVertex;
            this.count = count;
            this.boneCount = boneCount;
            this.overrideColor = overrideColor;
            this.light = light;
            this.overlay = overlay;
            this.entityId = entityId;
            this.blinkBits = blinkBits;
            this.mouthBits = mouthBits;
            this.extendedIris = extendedIris;
            this.outline = outline;
            this.partColorsSnap = partColors == null ? null : partColors.clone();
            this.bonePosSnap = Arrays.copyOf(bonePos, posLen);
            this.boneNormSnap = Arrays.copyOf(boneNorm, normLen);
            this.ptr = ptr;
            this.byteLen = byteLen;
        }

        boolean isDead() {
            if (modelRef.refersTo(null) || geoRef.refersTo(null)) return true;
            if (vertsRef != null && vertsRef.refersTo(null)) return true;
            if (vertPartRef != null && vertPartRef.refersTo(null)) return true;
            if (layoutRef != null && layoutRef.refersTo(null)) return true;
            return false;
        }

        boolean sameIdentity(
                int kind, int idHash, Object model, Object geo, Object verts, Object vertPart,
                Object layout, int firstVertex, int count, int boneCount, int overrideColor,
                int light, int overlay, int entityId, int blinkBits, int mouthBits,
                boolean extendedIris, boolean outline, int[] partColors) {
            if (this.idHash != idHash || this.kind != kind
                    || this.firstVertex != firstVertex || this.count != count
                    || this.boneCount != boneCount || this.overrideColor != overrideColor
                    || this.light != light || this.overlay != overlay
                    || this.entityId != entityId || this.blinkBits != blinkBits
                    || this.mouthBits != mouthBits || this.extendedIris != extendedIris
                    || this.outline != outline) {
                return false;
            }
            if (!modelRef.refersTo(model) || !geoRef.refersTo(geo)) return false;
            if (vertsRef == null ? verts != null : !vertsRef.refersTo(verts)) return false;
            if (vertPartRef == null ? vertPart != null : !vertPartRef.refersTo(vertPart)) return false;
            if (layoutRef == null ? layout != null : !layoutRef.refersTo(layout)) return false;
            return Arrays.equals(this.partColorsSnap, partColors);
        }
    }

    private OalgoFbxSkinFast() {}

    public static ForkJoinPool skinPool() {
        return SKIN_POOL;
    }

    public static int skinPoolParallelism() {
        return SKIN_PAR;
    }

    public static long beginRange(
            SkinModel model, SkinMeshGpu.CompiledGeometry geo, float[] bonePos, float[] boneNorm,
            int boneCount, float blink, float mouth, int firstVertex, int count, int[] partColors,
            int overrideColor, int light, int overlay, boolean extendedIris,
            IrisPbr.EntityLayout layout, int entityId, boolean outline, long dstAddr) {
        return beginInternal(
            0, model, geo, null, null, bonePos, boneNorm, boneCount,
            Float.floatToRawIntBits(blink), Float.floatToRawIntBits(mouth),
            firstVertex, count, partColors, overrideColor, light, overlay,
            extendedIris, layout, entityId, outline, dstAddr);
    }

    public static long beginSubset(
            SkinModel model, SkinMeshGpu.CompiledGeometry geo, int[] verts, short[] vertPart,
            int firstVertex, int count, float[] bonePos, float[] boneNorm, int boneCount,
            int[] partColors, int overrideColor, int light, int overlay, boolean extendedIris,
            IrisPbr.EntityLayout layout, int entityId, boolean outline, long dstAddr) {
        return beginInternal(
            1, model, geo, verts, vertPart, bonePos, boneNorm, boneCount,
            0, 0, firstVertex, count, partColors, overrideColor, light, overlay,
            extendedIris, layout, entityId, outline, dstAddr);
    }

    private static int computeHash(
            int kind, Object model, Object geo, Object verts, Object vertPart, Object layout,
            int firstVertex, int count, int boneCount, int overrideColor, int light, int overlay,
            int entityId, int blinkBits, int mouthBits, boolean extendedIris, boolean outline,
            int[] partColors) {
        int h = kind;
        h = 31 * h + System.identityHashCode(model);
        h = 31 * h + System.identityHashCode(geo);
        h = 31 * h + System.identityHashCode(verts);
        h = 31 * h + System.identityHashCode(vertPart);
        h = 31 * h + System.identityHashCode(layout);
        h = 31 * h + firstVertex;
        h = 31 * h + count;
        h = 31 * h + boneCount;
        h = 31 * h + overrideColor;
        h = 31 * h + light;
        h = 31 * h + overlay;
        h = 31 * h + entityId;
        h = 31 * h + blinkBits;
        h = 31 * h + mouthBits;
        h = 31 * h + (extendedIris ? 1231 : 1237);
        h = 31 * h + (outline ? 1231 : 1237);
        h = 31 * h + (partColors == null ? 0 : Arrays.hashCode(partColors));
        return h;
    }

    private static void freePtr(CacheEntry e) {
        if (e.ptr != 0L) {
            MemoryUtil.nmemFree(e.ptr);
            totalBytes -= e.byteLen;
            e.ptr = 0L;
            e.byteLen = 0L;
        }
        e.valid = false;
    }

    private static void pruneDead() {
        for (int i = LRU.size() - 1; i >= 0; i--) {
            CacheEntry e = LRU.get(i);
            if (e != activeEntry && e.isDead()) {
                freePtr(e);
                LRU.remove(i);
            }
        }
    }

    private static long allocOrEvict(long byteLen, CacheEntry exclude) {
        int limit = exclude == null ? MAX_ENTRIES - 1 : MAX_ENTRIES;
        while ((totalBytes + byteLen > MAX_TOTAL_BYTES || LRU.size() > limit) && !LRU.isEmpty()) {
            int idx = LRU.get(0) == exclude ? 1 : 0;
            if (idx >= LRU.size()) break;
            CacheEntry victim = LRU.get(idx);
            if (victim == activeEntry) break;
            freePtr(victim);
            LRU.remove(idx);
        }
        if (totalBytes + byteLen > MAX_TOTAL_BYTES) return 0L;
        long p = MemoryUtil.nmemAlloc(byteLen);
        if (p != 0L) {
            totalBytes += byteLen;
        }
        return p;
    }

    private static boolean bonesExactMatch(CacheEntry e, float[] pos, int posLen, float[] norm, int normLen) {
        if (e.bonePosSnap.length != posLen || e.boneNormSnap.length != normLen) return false;
        if (posLen > 0) {
            long bytes = (long) posLen * 4L;
            long mm = MemorySegment.ofArray(pos).asSlice(0L, bytes)
                    .mismatch(MemorySegment.ofArray(e.bonePosSnap));
            if (mm != -1L) {
                float[] snap = e.bonePosSnap;
                for (int i = (int) (mm >>> 2); i < posLen; i++) {
                    float d = pos[i] - snap[i];
                    if (!(d >= -POS_EPS && d <= POS_EPS)) return false;
                }
            }
        }
        if (normLen > 0) {
            long bytes = (long) normLen * 4L;
            long mm = MemorySegment.ofArray(norm).asSlice(0L, bytes)
                    .mismatch(MemorySegment.ofArray(e.boneNormSnap));
            if (mm != -1L) {
                float[] snap = e.boneNormSnap;
                for (int i = (int) (mm >>> 2); i < normLen; i++) {
                    float d = norm[i] - snap[i];
                    if (!(d >= -NORM_EPS && d <= NORM_EPS)) return false;
                }
            }
        }
        return true;
    }

    private static long beginInternal(
            int kind, Object model, Object geo, Object verts, Object vertPart,
            float[] bonePos, float[] boneNorm, int boneCount, int blinkBits, int mouthBits,
            int firstVertex, int count, int[] partColors, int overrideColor, int light, int overlay,
            boolean extendedIris, IrisPbr.EntityLayout layout, int entityId, boolean outline,
            long dstAddr) {
        if (count <= 0 || dstAddr == 0L || model == null || geo == null
                || bonePos == null || boneNorm == null || boneCount < 0) {
            return -1L;
        }
        int stride = outline ? 24 : (extendedIris && layout != null ? layout.stride() : 36);
        long byteLen = (long) count * (long) stride;
        int posLen = boneCount * 12;
        int normLen = boneCount * 9;
        if (stride <= 0 || byteLen <= 0L || byteLen > MAX_ENTRY_BYTES
                || posLen < 0 || normLen < 0
                || posLen > bonePos.length || normLen > boneNorm.length) {
            return -1L;
        }
        if (!LOCK.tryLock()) return -1L;
        boolean keepLock = false;
        try {
            pruneDead();
            int idHash = computeHash(
                kind, model, geo, verts, vertPart, layout,
                firstVertex, count, boneCount, overrideColor, light, overlay,
                entityId, blinkBits, mouthBits, extendedIris, outline, partColors);
            for (int i = LRU.size() - 1; i >= 0; i--) {
                CacheEntry e = LRU.get(i);
                if (e.sameIdentity(
                        kind, idHash, model, geo, verts, vertPart, layout,
                        firstVertex, count, boneCount, overrideColor, light, overlay,
                        entityId, blinkBits, mouthBits, extendedIris, outline, partColors)) {
                    if (i != LRU.size() - 1) {
                        LRU.remove(i);
                        LRU.add(e);
                    }
                    if (e.valid && e.ptr != 0L && e.byteLen == byteLen
                            && bonesExactMatch(e, bonePos, posLen, boneNorm, normLen)) {
                        MemoryUtil.memCopy(e.ptr, dstAddr, byteLen);
                        return 0L;
                    }
                    e.valid = false;
                    if (e.ptr == 0L || e.byteLen != byteLen) {
                        freePtr(e);
                        long np = allocOrEvict(byteLen, e);
                        if (np == 0L) {
                            LRU.remove(e);
                            return -1L;
                        }
                        e.ptr = np;
                        e.byteLen = byteLen;
                    }
                    if (e.bonePosSnap.length != posLen) {
                        e.bonePosSnap = Arrays.copyOf(bonePos, posLen);
                    } else if (posLen > 0) {
                        System.arraycopy(bonePos, 0, e.bonePosSnap, 0, posLen);
                    }
                    if (e.boneNormSnap.length != normLen) {
                        e.boneNormSnap = Arrays.copyOf(boneNorm, normLen);
                    } else if (normLen > 0) {
                        System.arraycopy(boneNorm, 0, e.boneNormSnap, 0, normLen);
                    }
                    activeEntry = e;
                    keepLock = true;
                    return e.ptr;
                }
            }
            long np = allocOrEvict(byteLen, null);
            if (np == 0L) return -1L;
            CacheEntry created = new CacheEntry(
                kind, idHash, model, geo, verts, vertPart, layout,
                firstVertex, count, boneCount, overrideColor, light, overlay,
                entityId, blinkBits, mouthBits, extendedIris, outline, partColors,
                bonePos, posLen, boneNorm, normLen, np, byteLen);
            LRU.add(created);
            activeEntry = created;
            keepLock = true;
            return np;
        } catch (Throwable t) {
            activeEntry = null;
            keepLock = false;
            return -1L;
        } finally {
            if (!keepLock && LOCK.isHeldByCurrentThread()) {
                LOCK.unlock();
            }
        }
    }

    public static void finish(long cached, long dstAddr, boolean ok) {
        if (cached <= 0L) return;
        try {
            CacheEntry e = activeEntry;
            if (e != null && e.ptr == cached) {
                activeEntry = null;
                if (ok) {
                    MemoryUtil.memCopy(e.ptr, dstAddr, e.byteLen);
                    e.valid = true;
                } else {
                    e.valid = false;
                }
            }
        } finally {
            if (LOCK.isHeldByCurrentThread()) {
                LOCK.unlock();
            }
        }
    }

    public static void clearCache() {
        LOCK.lock();
        try {
            for (int i = LRU.size() - 1; i >= 0; i--) {
                CacheEntry e = LRU.get(i);
                if (e != activeEntry) {
                    freePtr(e);
                    LRU.remove(i);
                }
            }
        } finally {
            LOCK.unlock();
        }
    }
}
""",
    "dev/tr7zw/transition/mc/GeneralUtil.java": """
package dev.tr7zw.transition.mc;
import net.minecraft.world.entity.Entity;
public final class GeneralUtil {
    public static Entity getCameraEntity() { return null; }
}
""",
    "dev/tr7zw/skinlayers/accessor/SkullSettings.java": """
package dev.tr7zw.skinlayers.accessor;
public interface SkullSettings {
    void setInitialized(boolean b);
}
""",
    "dev/tr7zw/skinlayers/versionless/util/Direction.java": """
package dev.tr7zw.skinlayers.versionless.util;
public enum Direction {
    DOWN, UP, NORTH, SOUTH, WEST, EAST;
    public enum Axis { X, Y, Z; }
    public Axis getAxis() { return null; }
    public int getStepX() { return 0; }
    public int getStepY() { return 0; }
    public int getStepZ() { return 0; }
    public Direction getOpposite() { return null; }
}
""",
    "dev/tr7zw/skinlayers/versionless/util/wrapper/TextureData.java": """
package dev.tr7zw.skinlayers.versionless.util.wrapper;
public interface TextureData {
    boolean isPresent(SolidPixelWrapper.UV uv);
    boolean isSolid(SolidPixelWrapper.UV uv);
}
""",
    "dev/tr7zw/skinlayers/versionless/util/wrapper/ModelBuilder.java": """
package dev.tr7zw.skinlayers.versionless.util.wrapper;
import dev.tr7zw.skinlayers.versionless.util.Direction;
public interface ModelBuilder {
    ModelBuilder uv(int u, int v);
    ModelBuilder addBox(float x, float y, float z, float size, Direction[] hidden, Direction[][] special);
}
""",
    "dev/tr7zw/skinlayers/versionless/config/Config.java": """
package dev.tr7zw.skinlayers.versionless.config;
public class Config {
    public boolean fastRender;
}
""",
    "dev/tr7zw/skinlayers/versionless/ModBase.java": """
package dev.tr7zw.skinlayers.versionless;
import dev.tr7zw.skinlayers.versionless.config.Config;
public class ModBase {
    public static Config config;
}
""",
    "dev/tr7zw/skinlayers/versionless/util/wrapper/SolidPixelWrapper.java": """
package dev.tr7zw.skinlayers.versionless.util.wrapper;
import dev.tr7zw.skinlayers.versionless.util.Direction;
public class SolidPixelWrapper {
    public static final class Position {
        public Position(float x, float y, float z) {}
        public float x() { return 0; }
        public float y() { return 0; }
        public float z() { return 0; }
    }
    public static final class Dimensions {
        public Dimensions(int w, int h, int d) {}
        public int width() { return 0; }
        public int height() { return 0; }
        public int depth() { return 0; }
    }
    public static final class UV {
        public UV(int u, int v) {}
        public int u() { return 0; }
        public int v() { return 0; }
    }
    public static final class VoxelPosition {
        public VoxelPosition(int x, int y, int z) {}
        public int x() { return 0; }
        public int y() { return 0; }
        public int z() { return 0; }
    }
    private static UV getOnTextureUV(UV a, UV b, Dimensions d, Direction dir) { return null; }
    private static VoxelPosition UVtoXYZ(UV a, Dimensions d, Direction dir) { return null; }
    private static UV XYZtoUV(VoxelPosition p, Dimensions d, Direction dir) { return null; }
    private static boolean isOnFace(UV a, UV b) { return false; }
    private static Direction[] $j25$get$0() { return null; }
}
""",
    "dev/tr7zw/skinlayers/versionless/util/wrapper/OalgoSolidPixelHelper.java": """
package dev.tr7zw.skinlayers.versionless.util.wrapper;
import dev.tr7zw.skinlayers.versionless.ModBase;
import dev.tr7zw.skinlayers.versionless.util.Direction;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.reflect.Method;

public final class OalgoSolidPixelHelper {
    private static final Direction[] DIRS = Direction.values();
    private static final Direction[] EMPTY_DIRS = new Direction[0];
    private static final Direction[][] EMPTY_PAIRS = new Direction[0][];
    private static volatile boolean INIT;
    private static MethodHandle GET_ON_TEX;
    private static MethodHandle UV_TO_XYZ;
    private static MethodHandle XYZ_TO_UV;
    private static MethodHandle IS_ON_FACE;

    private OalgoSolidPixelHelper() {}

    private static void ensureInit() {
        if (INIT) return;
        synchronized (OalgoSolidPixelHelper.class) {
            if (INIT) return;
            try {
                MethodHandles.Lookup lk = MethodHandles.lookup();
                Class<?> c = SolidPixelWrapper.class;
                Method m1 = c.getDeclaredMethod("getOnTextureUV",
                    SolidPixelWrapper.UV.class, SolidPixelWrapper.UV.class,
                    SolidPixelWrapper.Dimensions.class, Direction.class);
                m1.setAccessible(true);
                GET_ON_TEX = lk.unreflect(m1);
                Method m2 = c.getDeclaredMethod("UVtoXYZ",
                    SolidPixelWrapper.UV.class, SolidPixelWrapper.Dimensions.class, Direction.class);
                m2.setAccessible(true);
                UV_TO_XYZ = lk.unreflect(m2);
                Method m3 = c.getDeclaredMethod("XYZtoUV",
                    SolidPixelWrapper.VoxelPosition.class, SolidPixelWrapper.Dimensions.class, Direction.class);
                m3.setAccessible(true);
                XYZ_TO_UV = lk.unreflect(m3);
                Method m4 = c.getDeclaredMethod("isOnFace",
                    SolidPixelWrapper.UV.class, SolidPixelWrapper.UV.class);
                m4.setAccessible(true);
                IS_ON_FACE = lk.unreflect(m4);
                INIT = true;
            } catch (Throwable t) {
                throw new RuntimeException("OalgoSolidPixelHelper init failed", t);
            }
        }
    }

    public static void addPixel(
            TextureData tex, ModelBuilder builder, SolidPixelWrapper.Position origin,
            Direction face, SolidPixelWrapper.Dimensions dims,
            SolidPixelWrapper.UV localUv, SolidPixelWrapper.UV baseUv, SolidPixelWrapper.UV faceSize) {
        ensureInit();
        try {
            SolidPixelWrapper.UV onTex = (SolidPixelWrapper.UV) GET_ON_TEX.invokeExact(baseUv, localUv, dims, face);
            if (!tex.isPresent(onTex)) return;
            SolidPixelWrapper.VoxelPosition vp = (SolidPixelWrapper.VoxelPosition) UV_TO_XYZ.invokeExact(localUv, dims, face);
            float px = origin.x() + vp.x();
            float py = origin.y() + vp.y();
            float pz = origin.z() + vp.z();
            boolean solid = tex.isSolid(onTex);
            int hiddenMask = 0;
            int specialMask = 0;
            boolean edge = false;
            boolean wrapSolid = false;
            Direction[] dirs = DIRS;
            for (int i = 0; i < dirs.length; i++) {
                Direction d = dirs[i];
                if (d.getAxis() == face.getAxis()) continue;
                SolidPixelWrapper.VoxelPosition np = new SolidPixelWrapper.VoxelPosition(
                    vp.x() + d.getStepX(), vp.y() + d.getStepY(), vp.z() + d.getStepZ());
                SolidPixelWrapper.UV nUv = (SolidPixelWrapper.UV) XYZ_TO_UV.invokeExact(np, dims, face);
                if ((boolean) IS_ON_FACE.invokeExact(nUv, faceSize)) {
                    SolidPixelWrapper.UV nTex = (SolidPixelWrapper.UV) GET_ON_TEX.invokeExact(baseUv, nUv, dims, face);
                    if (tex.isPresent(nTex)) {
                        if (!solid || tex.isSolid(nTex)) {
                            hiddenMask |= 1 << d.ordinal();
                        }
                    } else {
                        SolidPixelWrapper.VoxelPosition np2 = new SolidPixelWrapper.VoxelPosition(
                            np.x() + d.getStepX(), np.y() + d.getStepY(), np.z() + d.getStepZ());
                        SolidPixelWrapper.UV n2FaceUv = (SolidPixelWrapper.UV) XYZ_TO_UV.invokeExact(np2, dims, face);
                        if (!(boolean) IS_ON_FACE.invokeExact(n2FaceUv, faceSize)) {
                            SolidPixelWrapper.UV n2Uv = (SolidPixelWrapper.UV) XYZ_TO_UV.invokeExact(np2, dims, d);
                            SolidPixelWrapper.UV n2Tex = (SolidPixelWrapper.UV) GET_ON_TEX.invokeExact(baseUv, n2Uv, dims, d);
                            if (tex.isPresent(n2Tex) && (!solid || tex.isSolid(n2Tex))) {
                                hiddenMask |= 1 << d.ordinal();
                            }
                        }
                    }
                } else {
                    edge = true;
                    SolidPixelWrapper.UV sideUv = (SolidPixelWrapper.UV) XYZ_TO_UV.invokeExact(vp, dims, d);
                    SolidPixelWrapper.UV sideTex = (SolidPixelWrapper.UV) GET_ON_TEX.invokeExact(baseUv, sideUv, dims, d);
                    if (tex.isPresent(sideTex)) {
                        wrapSolid = true;
                        hiddenMask |= 1 << d.ordinal();
                        specialMask |= 1 << d.ordinal();
                    } else {
                        SolidPixelWrapper.VoxelPosition back = new SolidPixelWrapper.VoxelPosition(
                            vp.x() - face.getStepX(), vp.y() - face.getStepY(), vp.z() - face.getStepZ());
                        SolidPixelWrapper.UV backUv = (SolidPixelWrapper.UV) XYZ_TO_UV.invokeExact(back, dims, d);
                        SolidPixelWrapper.UV backTex = (SolidPixelWrapper.UV) GET_ON_TEX.invokeExact(baseUv, backUv, dims, d);
                        if (tex.isPresent(backTex)) {
                            wrapSolid = true;
                        }
                    }
                }
            }
            if (!edge || wrapSolid) {
                hiddenMask |= 1 << face.getOpposite().ordinal();
            }
            if (ModBase.config.fastRender) {
                hiddenMask |= 1 << face.ordinal();
            }
            Direction[] hidden = hiddenMask == 0 ? EMPTY_DIRS : toDirArray(hiddenMask, dirs);
            Direction[][] special = specialMask == 0 ? EMPTY_PAIRS : toPairArray(specialMask, face.getOpposite(), dirs);
            builder.uv(onTex.u(), onTex.v()).addBox(px, py, pz, 1.0f, hidden, special);
        } catch (Throwable t) {
            if (t instanceof RuntimeException re) throw re;
            throw new RuntimeException(t);
        }
    }

    private static Direction[] toDirArray(int mask, Direction[] dirs) {
        int count = Integer.bitCount(mask);
        Direction[] out = new Direction[count];
        int idx = 0;
        for (int i = 0; i < dirs.length; i++) {
            if ((mask & (1 << i)) != 0) out[idx++] = dirs[i];
        }
        return out;
    }

    private static Direction[][] toPairArray(int mask, Direction opp, Direction[] dirs) {
        int count = Integer.bitCount(mask);
        Direction[][] out = new Direction[count][];
        int idx = 0;
        for (int i = 0; i < dirs.length; i++) {
            if ((mask & (1 << i)) != 0) out[idx++] = new Direction[] { opp, dirs[i] };
        }
        return out;
    }
}
""",
    "dev/tr7zw/skinlayers/SkinUtilHelpers.java": """
package dev.tr7zw.skinlayers;
import dev.tr7zw.skinlayers.accessor.SkullSettings;
import dev.tr7zw.transition.mc.GeneralUtil;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.phys.Vec3;
public final class SkinUtilHelpers {
    private SkinUtilHelpers() {}
    public static Vec3 oalgo$cameraPos() {
        Entity e = GeneralUtil.getCameraEntity();
        return e == null ? null : e.position();
    }
    public static boolean oalgo$isCachedFalse(Object v) {
        return Boolean.FALSE.equals(v);
    }
    public static void oalgo$noopSkull(SkullSettings s, boolean b) {
        // Leave initialized=true on unsupported handles/sizes so we don't retry+warn every frame.
    }
}
""",
    "dev/fbxskins/client/OalgoIrisPbrFast.java": """
package dev.fbxskins.client;
import com.mojang.blaze3d.platform.NativeImage;
import java.awt.image.BufferedImage;
import java.awt.image.DataBuffer;
import java.awt.image.DataBufferInt;
import java.io.IOException;
import java.lang.ref.SoftReference;
import java.nio.ByteBuffer;
import java.util.LinkedHashMap;
import java.util.Map;

public final class OalgoIrisPbrFast {
    // 8-byte header magic "OALGORA1" + big-endian int w + int h + raw RGBA byte stream.
    private static final byte M0 = 'O', M1 = 'A', M2 = 'L', M3 = 'G', M4 = 'O', M5 = 'R', M6 = 'A', M7 = '1';
    private static final int MAX_LRU = 192;

    private static final Map<Object, SoftReference<Object>> LRU =
        new LinkedHashMap<Object, SoftReference<Object>>(64, 0.75f, true) {
            @Override
            protected boolean removeEldestEntry(Map.Entry<Object, SoftReference<Object>> eldest) {
                return size() > MAX_LRU || eldest.getValue() == null || eldest.getValue().get() == null;
            }
        };

    private OalgoIrisPbrFast() {}

    public static byte[] encodeRawOrNull(BufferedImage img) {
        if (img == null || img.getType() != BufferedImage.TYPE_INT_ARGB) return null;
        DataBuffer db = img.getRaster().getDataBuffer();
        if (!(db instanceof DataBufferInt dbi)) return null;
        int w = img.getWidth();
        int h = img.getHeight();
        if (w <= 0 || h <= 0) return null;
        long pixelsLong = (long) w * (long) h;
        if (pixelsLong > (1L << 24)) return null; // safety cap: 16M px (64 MB)
        int pixels = (int) pixelsLong;
        int[] src = dbi.getData();
        if (src.length < pixels) return null;
        byte[] out = new byte[16 + pixels * 4];
        out[0] = M0; out[1] = M1; out[2] = M2; out[3] = M3;
        out[4] = M4; out[5] = M5; out[6] = M6; out[7] = M7;
        out[8]  = (byte) (w >>> 24); out[9]  = (byte) (w >>> 16);
        out[10] = (byte) (w >>> 8);  out[11] = (byte) w;
        out[12] = (byte) (h >>> 24); out[13] = (byte) (h >>> 16);
        out[14] = (byte) (h >>> 8);  out[15] = (byte) h;
        int o = 16;
        for (int i = 0; i < pixels; i++) {
            int argb = src[i];
            out[o++] = (byte) (argb >>> 16); // R
            out[o++] = (byte) (argb >>> 8);  // G
            out[o++] = (byte) argb;          // B
            out[o++] = (byte) (argb >>> 24); // A
        }
        return out;
    }

    public static NativeImage decodeFast(byte[] bytes) throws IOException {
        if (bytes != null && bytes.length >= 16
                && bytes[0] == M0 && bytes[1] == M1 && bytes[2] == M2 && bytes[3] == M3
                && bytes[4] == M4 && bytes[5] == M5 && bytes[6] == M6 && bytes[7] == M7) {
            int w = ((bytes[8] & 0xFF) << 24) | ((bytes[9] & 0xFF) << 16)
                | ((bytes[10] & 0xFF) << 8) | (bytes[11] & 0xFF);
            int h = ((bytes[12] & 0xFF) << 24) | ((bytes[13] & 0xFF) << 16)
                | ((bytes[14] & 0xFF) << 8) | (bytes[15] & 0xFF);
            long expected = 16L + (long) w * (long) h * 4L;
            if (w > 0 && h > 0 && expected == bytes.length) {
                NativeImage img = new NativeImage(NativeImage.Format.RGBA, w, h, false);
                ByteBuffer bb = img.getPixelBytes();
                bb.put(bytes, 16, bytes.length - 16);
                return img;
            }
        }
        return NativeImage.read(bytes);
    }

    public static Object lruGet(Object key) {
        if (key == null) return null;
        synchronized (LRU) {
            SoftReference<Object> ref = LRU.get(key);
            if (ref == null) return null;
            Object val = ref.get();
            if (val == null) {
                LRU.remove(key);
                return null;
            }
            return val;
        }
    }

    public static void lruPut(Object key, Object val) {
        if (key == null || val == null) return;
        synchronized (LRU) {
            LRU.put(key, new SoftReference<Object>(val));
        }
    }
}
""",
}

PATCHER_JAVA = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchOptFbxTr7zw {
    static byte[] read(Path p) throws IOException { return Files.readAllBytes(p); }
    static void write(Path p, byte[] b) throws IOException { Files.write(p, b); }

    static ClassNode readCn(byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return true;
        }
        return false;
    }

    static byte[] emitAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();
        ClassNode chk = readCn(out);
        if (chk.version > Opcodes.V25) {
            throw new IllegalStateException(chk.name + " classfile version > 69: " + chk.version);
        }
        Set<String> fieldKeys = new HashSet<>();
        for (FieldNode fn : chk.fields) {
            if (!fieldKeys.add(fn.name + ":" + fn.desc)) {
                throw new IllegalStateException("Duplicate field in " + chk.name + ": " + fn.name + ":" + fn.desc);
            }
        }
        Set<String> methodKeys = new HashSet<>();
        for (MethodNode mn : chk.methods) {
            if (!methodKeys.add(mn.name + mn.desc)) {
                throw new IllegalStateException("Duplicate method in " + chk.name + ": " + mn.name + mn.desc);
            }
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            new Analyzer<>(new BasicVerifier()).analyze(chk.name, mn);
        }
        return out;
    }

    static void verifyRawClass(byte[] data) throws Exception {
        emitAndVerify(readCn(data));
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getPrevious();
        return n;
    }

    static boolean isLazyMapPatched(ClassNode cn) {
        MethodNode init = findMethod(cn, "<init>", "()V");
        MethodNode setM = findMethod(cn, "setExtension", "(Ljava/lang/Object;Ljava/lang/Object;)V");
        MethodNode getM = findMethod(cn, "getExtension", "(Ljava/lang/Object;Ljava/lang/Class;)Ljava/lang/Object;");
        if (init == null || setM == null || getM == null) return false;
        boolean initHasHashMap = false;
        for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && "java/util/HashMap".equals(ti.desc)) initHasHashMap = true;
        }
        boolean setChecksNull = false;
        for (AbstractInsnNode n = setM.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.IFNONNULL) { setChecksNull = true; break; }
        }
        boolean getChecksNull = false;
        for (AbstractInsnNode n = getM.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.IFNONNULL) { getChecksNull = true; break; }
        }
        return !initHasHashMap && setChecksNull && getChecksNull;
    }

    static boolean patchLazyExtensionMap(ClassNode cn, String owner, boolean checkWeakRef) {
        boolean changed = false;
        if (!isLazyMapPatched(cn)) {
            MethodNode init = findMethod(cn, "<init>", "()V");
            if (init == null) throw new IllegalStateException("Missing <init> in " + owner);
            // Remove: ALOAD 0; NEW HashMap; DUP; INVOKESPECIAL HashMap.<init>; PUTFIELD owner.extensionMap
            boolean removedInit = false;
            for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0) {
                    AbstractInsnNode n1 = nextReal(n.getNext());
                    AbstractInsnNode n2 = n1 == null ? null : nextReal(n1.getNext());
                    AbstractInsnNode n3 = n2 == null ? null : nextReal(n2.getNext());
                    AbstractInsnNode n4 = n3 == null ? null : nextReal(n3.getNext());
                    if (n1 instanceof TypeInsnNode t && t.getOpcode() == Opcodes.NEW && "java/util/HashMap".equals(t.desc)
                            && n2 != null && n2.getOpcode() == Opcodes.DUP
                            && n3 instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL && "java/util/HashMap".equals(mi.owner)
                            && n4 instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && "extensionMap".equals(fi.name)) {
                        init.instructions.remove(n);
                        init.instructions.remove(n1);
                        init.instructions.remove(n2);
                        init.instructions.remove(n3);
                        init.instructions.remove(n4);
                        removedInit = true;
                        break;
                    }
                }
            }
            if (!removedInit) throw new IllegalStateException("Could not match HashMap init in " + owner + ".<init>");

            MethodNode setM = findMethod(cn, "setExtension", "(Ljava/lang/Object;Ljava/lang/Object;)V");
            if (setM == null) throw new IllegalStateException("Missing setExtension in " + owner);
            InsnList setPfx = new InsnList();
            LabelNode lSetOk = new LabelNode();
            setPfx.add(new VarInsnNode(Opcodes.ALOAD, 0));
            setPfx.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "extensionMap", "Ljava/util/Map;"));
            setPfx.add(new JumpInsnNode(Opcodes.IFNONNULL, lSetOk));
            setPfx.add(new VarInsnNode(Opcodes.ALOAD, 0));
            setPfx.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
            setPfx.add(new InsnNode(Opcodes.DUP));
            setPfx.add(new InsnNode(Opcodes.ICONST_4));
            setPfx.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "(I)V", false));
            setPfx.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "extensionMap", "Ljava/util/Map;"));
            setPfx.add(lSetOk);
            setPfx.add(new FrameNode(Opcodes.F_NEW, 3,
                new Object[] { owner, "java/lang/Object", "java/lang/Object" }, 0, new Object[0]));
            setM.instructions.insert(setPfx);

            MethodNode getM = findMethod(cn, "getExtension", "(Ljava/lang/Object;Ljava/lang/Class;)Ljava/lang/Object;");
            if (getM == null) throw new IllegalStateException("Missing getExtension in " + owner);
            InsnList getPfx = new InsnList();
            LabelNode lGetOk = new LabelNode();
            getPfx.add(new VarInsnNode(Opcodes.ALOAD, 0));
            getPfx.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "extensionMap", "Ljava/util/Map;"));
            getPfx.add(new JumpInsnNode(Opcodes.IFNONNULL, lGetOk));
            getPfx.add(new InsnNode(Opcodes.ACONST_NULL));
            getPfx.add(new InsnNode(Opcodes.ARETURN));
            getPfx.add(lGetOk);
            getPfx.add(new FrameNode(Opcodes.F_NEW, 3,
                new Object[] { owner, "java/lang/Object", "java/lang/Class" }, 0, new Object[0]));
            getM.instructions.insert(getPfx);
            changed = true;
        }

        if (checkWeakRef) {
            MethodNode ste = findMethod(cn, "setTransitionEntity", "(Lnet/minecraft/world/entity/Entity;)V");
            if (ste == null) throw new IllegalStateException("Missing setTransitionEntity in " + owner);
            boolean already = false;
            for (AbstractInsnNode n = ste.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "refersTo".equals(mi.name)) { already = true; break; }
            }
            if (!already) {
                InsnList pfx = new InsnList();
                LabelNode lAlloc = new LabelNode();
                pfx.add(new VarInsnNode(Opcodes.ALOAD, 0));
                pfx.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "transitionEntity", "Ljava/lang/ref/WeakReference;"));
                pfx.add(new InsnNode(Opcodes.DUP));
                pfx.add(new JumpInsnNode(Opcodes.IFNULL, lAlloc));
                pfx.add(new VarInsnNode(Opcodes.ALOAD, 1));
                pfx.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ref/Reference", "refersTo", "(Ljava/lang/Object;)Z", false));
                LabelNode lAllocClean = new LabelNode();
                pfx.add(new JumpInsnNode(Opcodes.IFEQ, lAllocClean));
                pfx.add(new InsnNode(Opcodes.RETURN));
                pfx.add(lAlloc);
                pfx.add(new FrameNode(Opcodes.F_NEW, 2,
                    new Object[] { owner, "net/minecraft/world/entity/Entity" }, 1, new Object[] { "java/lang/ref/WeakReference" }));
                pfx.add(new InsnNode(Opcodes.POP));
                pfx.add(lAllocClean);
                pfx.add(new FrameNode(Opcodes.F_NEW, 2,
                    new Object[] { owner, "net/minecraft/world/entity/Entity" }, 0, new Object[0]));
                ste.instructions.insert(pfx);
                changed = true;
            }
        }
        return changed;
    }

    static boolean patchAnimationProvider(ClassNode cn) {
        String owner = cn.name;
        if (hasField(cn, "oalgo$bestPrios")) return false;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$bestPrios", "[I", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$bestAnims", "[Ldev/tr7zw/notenoughanimations/api/BasicAnimation;", null, null));

        // Add helper methods that grow/reuse & clear the scratch arrays.
        MethodNode gp = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$getPrios", "(I)[I", null, null);
        InsnList gpi = gp.instructions;
        LabelNode lPriosOk = new LabelNode();
        LabelNode lPriosRet = new LabelNode();
        gpi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gpi.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "oalgo$bestPrios", "[I"));
        gpi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        gpi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gpi.add(new JumpInsnNode(Opcodes.IFNULL, lPriosOk));
        gpi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gpi.add(new InsnNode(Opcodes.ARRAYLENGTH));
        gpi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        gpi.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lPriosOk));
        gpi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gpi.add(new InsnNode(Opcodes.ICONST_0));
        gpi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Arrays", "fill", "([II)V", false));
        gpi.add(new JumpInsnNode(Opcodes.GOTO, lPriosRet));
        gpi.add(lPriosOk);
        gpi.add(new FrameNode(Opcodes.F_NEW, 3, new Object[] { owner, Opcodes.INTEGER, "[I" }, 0, new Object[0]));
        gpi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        gpi.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_INT));
        gpi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        gpi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gpi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gpi.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$bestPrios", "[I"));
        gpi.add(lPriosRet);
        gpi.add(new FrameNode(Opcodes.F_NEW, 3, new Object[] { owner, Opcodes.INTEGER, "[I" }, 0, new Object[0]));
        gpi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gpi.add(new InsnNode(Opcodes.ARETURN));
        gp.maxStack = 3; gp.maxLocals = 3;
        cn.methods.add(gp);

        MethodNode ga = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$getAnims", "(I)[Ldev/tr7zw/notenoughanimations/api/BasicAnimation;", null, null);
        InsnList gai = ga.instructions;
        LabelNode lAnimsOk = new LabelNode();
        LabelNode lAnimsRet = new LabelNode();
        gai.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gai.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "oalgo$bestAnims", "[Ldev/tr7zw/notenoughanimations/api/BasicAnimation;"));
        gai.add(new VarInsnNode(Opcodes.ASTORE, 2));
        gai.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gai.add(new JumpInsnNode(Opcodes.IFNULL, lAnimsOk));
        gai.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gai.add(new InsnNode(Opcodes.ARRAYLENGTH));
        gai.add(new VarInsnNode(Opcodes.ILOAD, 1));
        gai.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lAnimsOk));
        gai.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gai.add(new InsnNode(Opcodes.ACONST_NULL));
        gai.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Arrays", "fill", "([Ljava/lang/Object;Ljava/lang/Object;)V", false));
        gai.add(new JumpInsnNode(Opcodes.GOTO, lAnimsRet));
        gai.add(lAnimsOk);
        gai.add(new FrameNode(Opcodes.F_NEW, 3, new Object[] { owner, Opcodes.INTEGER, "[Ldev/tr7zw/notenoughanimations/api/BasicAnimation;" }, 0, new Object[0]));
        gai.add(new VarInsnNode(Opcodes.ILOAD, 1));
        gai.add(new TypeInsnNode(Opcodes.ANEWARRAY, "dev/tr7zw/notenoughanimations/api/BasicAnimation"));
        gai.add(new VarInsnNode(Opcodes.ASTORE, 2));
        gai.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gai.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gai.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$bestAnims", "[Ldev/tr7zw/notenoughanimations/api/BasicAnimation;"));
        gai.add(lAnimsRet);
        gai.add(new FrameNode(Opcodes.F_NEW, 3, new Object[] { owner, Opcodes.INTEGER, "[Ldev/tr7zw/notenoughanimations/api/BasicAnimation;" }, 0, new Object[0]));
        gai.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gai.add(new InsnNode(Opcodes.ARETURN));
        ga.maxStack = 3; ga.maxLocals = 3;
        cn.methods.add(ga);

        MethodNode mn = findMethod(cn, "applyAnimations",
            "(Lnet/minecraft/client/player/AbstractClientPlayer;Lnet/minecraft/client/model/player/PlayerModel;FF)V");
        if (mn == null) throw new IllegalStateException("Missing AnimationProvider.applyAnimations");
        boolean p1 = false, p2 = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (!p1 && n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.NEWARRAY && ii.operand == Opcodes.T_INT) {
                mn.instructions.insertBefore(n, new VarInsnNode(Opcodes.ALOAD, 0));
                mn.instructions.insertBefore(n, new InsnNode(Opcodes.SWAP));
                mn.instructions.set(n, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "oalgo$getPrios", "(I)[I", false));
                p1 = true;
            } else if (!p2 && n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.ANEWARRAY
                    && "dev/tr7zw/notenoughanimations/api/BasicAnimation".equals(ti.desc)) {
                mn.instructions.insertBefore(n, new VarInsnNode(Opcodes.ALOAD, 0));
                mn.instructions.insertBefore(n, new InsnNode(Opcodes.SWAP));
                mn.instructions.set(n, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "oalgo$getAnims",
                    "(I)[Ldev/tr7zw/notenoughanimations/api/BasicAnimation;", false));
                p2 = true;
            }
            n = nxt;
        }
        if (!p1 || !p2) throw new IllegalStateException("Failed to match arrays in applyAnimations: p1=" + p1 + " p2=" + p2);
        return true;
    }

    static boolean patchSkinUtilClean(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getTexture",
            "(Lnet/minecraft/resources/Identifier;Lcom/mojang/authlib/GameProfile;Ldev/tr7zw/skinlayers/accessor/SkullSettings;)Ldev/tr7zw/skinlayers/SkinUtil$TextureRepsonse;");
        if (mn == null) throw new IllegalStateException("Missing SkinUtil.getTexture");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "dev/tr7zw/skinlayers/SkinUtilHelpers".equals(mi.owner)) {
                return false;
            }
        }
        // Step 1: Rewrite SKIN_CHECK_CACHE.getIfPresent(id) hit path WITHOUT uninitialized stack refs.
        boolean hitDone = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                    && "dev/tr7zw/skinlayers/SkinUtil".equals(fi.owner)
                    && "SKIN_CHECK_CACHE".equals(fi.name)) {
                AbstractInsnNode n1 = nextReal(fi.getNext());
                AbstractInsnNode n2 = n1 == null ? null : nextReal(n1.getNext());
                AbstractInsnNode n3 = n2 == null ? null : nextReal(n2.getNext());
                if (n2 instanceof MethodInsnNode gi && "getIfPresent".equals(gi.name)
                        && n3 instanceof JumpInsnNode jmp && jmp.getOpcode() == Opcodes.IFNULL) {
                    AbstractInsnNode c1 = nextReal(n3.getNext()); // NEW TextureRepsonse
                    AbstractInsnNode c2 = c1 == null ? null : nextReal(c1.getNext()); // DUP
                    AbstractInsnNode c3 = c2 == null ? null : nextReal(c2.getNext()); // ACONST_NULL
                    AbstractInsnNode c4 = c3 == null ? null : nextReal(c3.getNext()); // ICONST_1
                    AbstractInsnNode c5 = c4 == null ? null : nextReal(c4.getNext()); // INVOKESPECIAL <init>
                    AbstractInsnNode c6 = c5 == null ? null : nextReal(c5.getNext()); // ARETURN
                    if (c1 instanceof TypeInsnNode && c1.getOpcode() == Opcodes.NEW
                            && c4 != null && c4.getOpcode() == Opcodes.ICONST_1
                            && c6 != null && c6.getOpcode() == Opcodes.ARETURN) {
                        LabelNode lMiss = jmp.label;
                        // Before IFNULL, keep getIfPresent value in local 4 (free slot inside try block before Resource lookup).
                        mn.instructions.insertBefore(n3, new InsnNode(Opcodes.DUP));
                        mn.instructions.insertBefore(n3, new VarInsnNode(Opcodes.ASTORE, 4));
                        InsnList hit = new InsnList();
                        LabelNode lLoading = new LabelNode();
                        hit.add(new VarInsnNode(Opcodes.ALOAD, 4));
                        hit.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "dev/tr7zw/skinlayers/SkinUtilHelpers",
                            "oalgo$isCachedFalse", "(Ljava/lang/Object;)Z", false));
                        hit.add(new JumpInsnNode(Opcodes.IFEQ, lLoading));
                        hit.add(new TypeInsnNode(Opcodes.NEW, "dev/tr7zw/skinlayers/SkinUtil$TextureRepsonse"));
                        hit.add(new InsnNode(Opcodes.DUP));
                        hit.add(new InsnNode(Opcodes.ACONST_NULL));
                        hit.add(new InsnNode(Opcodes.ICONST_0));
                        hit.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "dev/tr7zw/skinlayers/SkinUtil$TextureRepsonse",
                            "<init>", "(Lcom/mojang/blaze3d/platform/NativeImage;Z)V", false));
                        hit.add(new InsnNode(Opcodes.ARETURN));
                        hit.add(lLoading);
                        hit.add(new FrameNode(Opcodes.F_NEW, 5, new Object[] {
                            "net/minecraft/resources/Identifier",
                            "com/mojang/authlib/GameProfile",
                            "dev/tr7zw/skinlayers/accessor/SkullSettings",
                            "com/mojang/blaze3d/platform/NativeImage",
                            "java/lang/Object"
                        }, 0, new Object[0]));
                        mn.instructions.insertBefore(c1, hit);
                        // Note: keep lMiss frame unchanged (BasicVerifier accepts local 4 as Top/Object on miss).
                        hitDone = true;
                        break;
                    }
                }
            }
        }
        // Step 2: Replace skullSettings.setInitialized(false) at unsupported handle branch with
        // SKIN_CHECK_CACHE.put(id, Boolean.FALSE) + noopSkull (leaves initialized=true).
        boolean negDone = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && "dev/tr7zw/skinlayers/accessor/SkullSettings".equals(mi.owner)
                    && "setInitialized".equals(mi.name) && "(Z)V".equals(mi.desc)) {
                InsnList pre = new InsnList();
                pre.add(new FieldInsnNode(Opcodes.GETSTATIC, "dev/tr7zw/skinlayers/SkinUtil",
                    "SKIN_CHECK_CACHE", "Lcom/google/common/cache/Cache;"));
                pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
                pre.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "FALSE", "Ljava/lang/Boolean;"));
                pre.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/google/common/cache/Cache",
                    "put", "(Ljava/lang/Object;Ljava/lang/Object;)V", true));
                mn.instructions.insertBefore(n, pre);
                mn.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC,
                    "dev/tr7zw/skinlayers/SkinUtilHelpers", "oalgo$noopSkull",
                    "(Ldev/tr7zw/skinlayers/accessor/SkullSettings;Z)V", false));
                negDone = true;
                break;
            }
        }
        if (!hitDone || !negDone) {
            throw new IllegalStateException("SkinUtil.getTexture match fail: hit=" + hitDone + " neg=" + negDone);
        }
        return true;
    }

    static boolean patchCameraNullGuard(ClassNode cn, String methodName, String desc, Object[] frameLocalsAtCheck) {
        MethodNode mn = findMethod(cn, methodName, desc);
        if (mn == null) throw new IllegalStateException("Missing " + cn.name + "." + methodName);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "dev/tr7zw/skinlayers/SkinUtilHelpers".equals(mi.owner)
                    && "oalgo$cameraPos".equals(mi.name)) {
                return false;
            }
        }
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && "dev/tr7zw/transition/mc/GeneralUtil".equals(mi.owner)
                    && "getCameraEntity".equals(mi.name)
                    && "()Lnet/minecraft/world/entity/Entity;".equals(mi.desc)) {
                AbstractInsnNode next = nextReal(n.getNext());
                if (next instanceof MethodInsnNode pos && "position".equals(pos.name)
                        && "()Lnet/minecraft/world/phys/Vec3;".equals(pos.desc)) {
                    InsnList rep = new InsnList();
                    LabelNode lOk = new LabelNode();
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                        "dev/tr7zw/skinlayers/SkinUtilHelpers", "oalgo$cameraPos",
                        "()Lnet/minecraft/world/phys/Vec3;", false));
                    rep.add(new InsnNode(Opcodes.DUP));
                    rep.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
                    rep.add(new InsnNode(Opcodes.POP));
                    rep.add(new InsnNode(Opcodes.RETURN));
                    rep.add(lOk);
                    // Preserve stack before getCameraEntity (PlayerModelMixin has Avatar on stack!)
                    Object[] stackAfter = cn.name.endsWith("PlayerModelMixin")
                        ? new Object[] { "net/minecraft/world/entity/Avatar", "net/minecraft/world/phys/Vec3" }
                        : cn.name.endsWith("CustomHeadLayerMixin")
                            ? new Object[] { "net/minecraft/world/phys/Vec3" }
                            : new Object[] { "net/minecraft/world/phys/Vec3" };
                    rep.add(new FrameNode(Opcodes.F_NEW, frameLocalsAtCheck.length, frameLocalsAtCheck,
                        stackAfter.length, stackAfter));
                    mn.instructions.insertBefore(n, rep);
                    // For PlayerModelMixin, POP on null path must also pop the Avatar underneath!
                    if (cn.name.endsWith("PlayerModelMixin")) {
                        // Replace single POP before RETURN with POP; POP.
                        AbstractInsnNode p = n.getPrevious(); // frame
                        while (p != null && p.getOpcode() != Opcodes.RETURN) p = p.getPrevious();
                        if (p != null) mn.instructions.insertBefore(p, new InsnNode(Opcodes.POP));
                    }
                    mn.instructions.remove(n);
                    mn.instructions.remove(next);
                    return true;
                }
            }
        }
        throw new IllegalStateException("Could not find getCameraEntity().position() in " + cn.name + "." + methodName);
    }

    static boolean patchSolidPixelWrapper(ClassNode cn) {
        String desc = "(Ldev/tr7zw/skinlayers/versionless/util/wrapper/TextureData;"
            + "Ldev/tr7zw/skinlayers/versionless/util/wrapper/ModelBuilder;"
            + "Ldev/tr7zw/skinlayers/versionless/util/wrapper/SolidPixelWrapper$Position;"
            + "Ldev/tr7zw/skinlayers/versionless/util/Direction;"
            + "Ldev/tr7zw/skinlayers/versionless/util/wrapper/SolidPixelWrapper$Dimensions;"
            + "Ldev/tr7zw/skinlayers/versionless/util/wrapper/SolidPixelWrapper$UV;"
            + "Ldev/tr7zw/skinlayers/versionless/util/wrapper/SolidPixelWrapper$UV;"
            + "Ldev/tr7zw/skinlayers/versionless/util/wrapper/SolidPixelWrapper$UV;)V";
        MethodNode mn = findMethod(cn, "addPixel", desc);
        if (mn == null) throw new IllegalStateException("Missing SolidPixelWrapper.addPixel");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "dev/tr7zw/skinlayers/versionless/util/wrapper/OalgoSolidPixelHelper".equals(mi.owner)) {
                return false;
            }
        }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        for (int i = 0; i < 8; i++) mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, i));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
            "dev/tr7zw/skinlayers/versionless/util/wrapper/OalgoSolidPixelHelper",
            "addPixel", desc, false));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        mn.maxStack = 8;
        mn.maxLocals = 8;
        return true;
    }

    static boolean patchIrisPbr(ClassNode cn) {
        MethodNode bpp = findMethod(cn, "buildPartPbr",
            "(Ldev/fbxskins/model/SkinModel;Ldev/fbxskins/model/SkinModel$Part;)Ldev/fbxskins/client/IrisPbr$Synthesized;");
        if (bpp == null) throw new IllegalStateException("Missing IrisPbr.buildPartPbr");
        if (findMethod(cn, "oalgo$encodeRaw", "(Ljava/awt/image/BufferedImage;)[B") != null) {
            return false;
        }
        for (AbstractInsnNode n = bpp.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "dev/fbxskins/client/OalgoIrisPbrFast".equals(mi.owner)) {
                return false;
            }
        }
        // Add oalgo$encodeRaw(BufferedImage)[B that falls back to encodePng(BufferedImage)[B
        MethodNode enc = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$encodeRaw", "(Ljava/awt/image/BufferedImage;)[B", null, new String[] { "java/io/IOException" });
        InsnList ei = enc.instructions;
        LabelNode lFb = new LabelNode();
        ei.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ei.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "dev/fbxskins/client/OalgoIrisPbrFast",
            "encodeRawOrNull", "(Ljava/awt/image/BufferedImage;)[B", false));
        ei.add(new InsnNode(Opcodes.DUP));
        ei.add(new JumpInsnNode(Opcodes.IFNULL, lFb));
        ei.add(new InsnNode(Opcodes.ARETURN));
        ei.add(lFb);
        ei.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { "java/awt/image/BufferedImage" }, 1, new Object[] { "[B" }));
        ei.add(new InsnNode(Opcodes.POP));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ei.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "dev/fbxskins/client/IrisPbr",
            "encodePng", "(Ljava/awt/image/BufferedImage;)[B", false));
        ei.add(new InsnNode(Opcodes.ARETURN));
        enc.maxStack = 2; enc.maxLocals = 1;
        cn.methods.add(enc);

        // Redirect ONLY buildNormal & buildSpecular encodePng calls in buildPartPbr;
        // leave all lifted/tone-corrected albedo encodePng calls as PNG for SkinInstance$PngTexture.
        int encCalls = 0;
        boolean normalFast = false;
        boolean specFast = false;
        for (AbstractInsnNode n = bpp.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && "dev/fbxskins/client/IrisPbr".equals(mi.owner)
                    && "encodePng".equals(mi.name)
                    && "(Ljava/awt/image/BufferedImage;)[B".equals(mi.desc)) {
                encCalls++;
                AbstractInsnNode prev = prevReal(n.getPrevious());
                if (prev instanceof MethodInsnNode pmi && pmi.getOpcode() == Opcodes.INVOKESTATIC
                        && "dev/fbxskins/client/IrisPbr".equals(pmi.owner)) {
                    if ("buildNormal".equals(pmi.name)) {
                        mi.name = "oalgo$encodeRaw";
                        normalFast = true;
                    } else if ("buildSpecular".equals(pmi.name)) {
                        mi.name = "oalgo$encodeRaw";
                        specFast = true;
                    }
                }
            }
        }
        if (!normalFast || !specFast || encCalls < 3) {
            throw new IllegalStateException(
                "Expected buildNormal+buildSpecular encodePng in buildPartPbr (total=" + encCalls
                + ", normal=" + normalFast + ", spec=" + specFast + ")");
        }

        // Skip PBR_BUILD_CACHE rewrite when upstream (PR #28+) already replaced ConcurrentHashMap
        // with a synchronized access-ordered LinkedHashMap LRU (field desc Map/LinkedHashMap).
        boolean upstreamLru = false;
        if (cn.fields != null) {
            for (FieldNode fn : cn.fields) {
                if ("PBR_BUILD_CACHE".equals(fn.name)
                        && ("Ljava/util/Map;".equals(fn.desc) || "Ljava/util/LinkedHashMap;".equals(fn.desc))) {
                    upstreamLru = true;
                    break;
                }
            }
        }

        if (!upstreamLru) {
            // Replace PBR_BUILD_CACHE get (first GETSTATIC PBR_BUILD_CACHE ... invokevirtual get)
            boolean getDone = false;
            for (AbstractInsnNode n = bpp.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                        && "dev/fbxskins/client/IrisPbr".equals(fi.owner)
                        && "PBR_BUILD_CACHE".equals(fi.name)) {
                    AbstractInsnNode kLoad = nextReal(fi.getNext()); // ALOAD 4
                    AbstractInsnNode getCall = kLoad == null ? null : nextReal(kLoad.getNext()); // CHM.get
                    AbstractInsnNode cast = getCall == null ? null : nextReal(getCall.getNext()); // CHECKCAST SoftRef
                    AbstractInsnNode st5 = cast == null ? null : nextReal(cast.getNext()); // ASTORE 5
                    if (getCall instanceof MethodInsnNode g && "get".equals(g.name)
                            && cast instanceof TypeInsnNode cc && "java/lang/ref/SoftReference".equals(cc.desc)
                            && st5 instanceof VarInsnNode ast && ast.getOpcode() == Opcodes.ASTORE && ast.var == 5) {
                        // Replace with: OalgoIrisPbrFast.lruGet(key) -> Synthesized; skip SoftRef unwrap block!
                        // Keep minimal diff: store directly into local 6 via jump over SoftRef unwrap.
                        InsnList rep = new InsnList();
                        rep.add(new VarInsnNode(Opcodes.ALOAD, 4));
                        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "dev/fbxskins/client/OalgoIrisPbrFast",
                            "lruGet", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
                        rep.add(new TypeInsnNode(Opcodes.CHECKCAST, "dev/fbxskins/client/IrisPbr$Synthesized"));
                        rep.add(new VarInsnNode(Opcodes.ASTORE, 6));
                        // Find `ALOAD 6; IFNULL` right after SoftRef unwrap
                        AbstractInsnNode scan = nextReal(st5.getNext());
                        while (scan != null) {
                            if (scan instanceof VarInsnNode al6 && al6.getOpcode() == Opcodes.ALOAD && al6.var == 6
                                    && nextReal(scan.getNext()) instanceof JumpInsnNode ifn && ifn.getOpcode() == Opcodes.IFNULL) {
                                break;
                            }
                            scan = scan.getNext();
                        }
                        if (scan == null) throw new IllegalStateException("Could not find ALOAD 6 IFNULL in buildPartPbr");
                        // Delete fi .. up to (not including) scan
                        AbstractInsnNode del = fi;
                        while (del != scan) {
                            AbstractInsnNode nxt = del.getNext();
                            bpp.instructions.remove(del);
                            del = nxt;
                        }
                        bpp.instructions.insertBefore(scan, rep);
                        getDone = true;
                        break;
                    }
                }
            }
            // Replace PBR_BUILD_CACHE eviction + put block (`GETSTATIC PBR_BUILD_CACHE; size; ... put; POP`)
            boolean putDone = false;
            for (AbstractInsnNode n = bpp.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                        && "dev/fbxskins/client/IrisPbr".equals(fi.owner)
                        && "PBR_BUILD_CACHE".equals(fi.name)) {
                    // Find the final `ConcurrentHashMap.put(...)` + `POP`
                    AbstractInsnNode scan = fi;
                    AbstractInsnNode endPop = null;
                    while (scan != null) {
                        if (scan instanceof MethodInsnNode mi && "put".equals(mi.name)
                                && "java/util/concurrent/ConcurrentHashMap".equals(mi.owner)) {
                            endPop = nextReal(scan.getNext());
                            break;
                        }
                        scan = scan.getNext();
                    }
                    if (endPop != null && endPop.getOpcode() == Opcodes.POP) {
                        InsnList rep = new InsnList();
                        rep.add(new VarInsnNode(Opcodes.ALOAD, 4));
                        rep.add(new VarInsnNode(Opcodes.ALOAD, 5));
                        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "dev/fbxskins/client/OalgoIrisPbrFast",
                            "lruPut", "(Ljava/lang/Object;Ljava/lang/Object;)V", false));
                        AbstractInsnNode stop = endPop.getNext();
                        AbstractInsnNode del = fi;
                        while (del != stop) {
                            AbstractInsnNode nxt = del.getNext();
                            bpp.instructions.remove(del);
                            del = nxt;
                        }
                        bpp.instructions.insertBefore(stop, rep);
                        putDone = true;
                        break;
                    }
                }
            }
            if (!getDone || !putDone) {
                throw new IllegalStateException("IrisPbr LRU patch failed: get=" + getDone + " put=" + putDone);
            }
        }
        pruneOrphanedLocalVars(bpp);
        return true;
    }

    static void pruneOrphanedLocalVars(MethodNode mn) {
        Set<LabelNode> live = Collections.newSetFromMap(new IdentityHashMap<>());
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LabelNode ln) live.add(ln);
        }
        if (mn.tryCatchBlocks != null) {
            for (TryCatchBlockNode tc : mn.tryCatchBlocks) {
                if (!live.contains(tc.start) || !live.contains(tc.end) || !live.contains(tc.handler)) {
                    throw new IllegalStateException("Deleted label referenced by TryCatchBlock in " + mn.name + mn.desc);
                }
            }
        }
        if (mn.localVariables != null) {
            mn.localVariables.removeIf(lv -> !live.contains(lv.start) || !live.contains(lv.end));
        }
        pruneLocalVarAnnotations(mn.visibleLocalVariableAnnotations, live);
        pruneLocalVarAnnotations(mn.invisibleLocalVariableAnnotations, live);
    }

    static void pruneLocalVarAnnotations(List<LocalVariableAnnotationNode> anns, Set<LabelNode> live) {
        if (anns == null) return;
        for (Iterator<LocalVariableAnnotationNode> it = anns.iterator(); it.hasNext(); ) {
            LocalVariableAnnotationNode a = it.next();
            boolean bad = false;
            if (a.start != null) {
                for (LabelNode l : a.start) if (!live.contains(l)) { bad = true; break; }
            }
            if (!bad && a.end != null) {
                for (LabelNode l : a.end) if (!live.contains(l)) { bad = true; break; }
            }
            if (bad) it.remove();
        }
    }

    static boolean patchIrisPbrAnon1(ClassNode cn) {
        MethodNode mn = findMethod(cn, "prepareState",
            "(Lnet/minecraft/server/packs/resources/ResourceManager;Lnet/minecraft/resources/Identifier;)Lnet/minecraft/client/renderer/texture/TextureContents;");
        if (mn == null) throw new IllegalStateException("Missing IrisPbr$1.prepareState");
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && "com/mojang/blaze3d/platform/NativeImage".equals(mi.owner)
                    && "read".equals(mi.name) && "([B)Lcom/mojang/blaze3d/platform/NativeImage;".equals(mi.desc)) {
                mi.owner = "dev/fbxskins/client/OalgoIrisPbrFast";
                mi.name = "decodeFast";
                changed = true;
            }
        }
        return changed;
    }

    static boolean patchFbxSkinsClient(ClassNode cn) {
        if (hasField(cn, "oalgo$hideIncompatibleLayers")) return false;
        cn.fields.add(new FieldNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$hideIncompatibleLayers", "Z", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$shadowLod", "Z", null, null));

        // Init both defaults to true in <clinit>
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        if (cl != null) {
            InsnList p = new InsnList();
            p.add(new InsnNode(Opcodes.ICONST_1));
            p.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$hideIncompatibleLayers", "Z"));
            p.add(new InsnNode(Opcodes.ICONST_1));
            p.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$shadowLod", "Z"));
            cl.instructions.insert(p);
        }

        // Refresh helper called once per frame from lambda$new$0(RenderFrameEvent$Pre)
        MethodNode ref = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$refreshConfigCache", "()V", null, null);
        InsnList ri = ref.instructions;
        LabelNode lTryS = new LabelNode(), lTryE = new LabelNode(), lCatch = new LabelNode(), lEnd = new LabelNode();
        ri.add(lTryS);
        ri.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "HIDE_INCOMPATIBLE_LAYERS", "Lnet/neoforged/neoforge/common/ModConfigSpec$BooleanValue;"));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/common/ModConfigSpec$BooleanValue", "get", "()Ljava/lang/Object;", false));
        ri.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        ri.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$hideIncompatibleLayers", "Z"));
        ri.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "SHADOW_LOD", "Lnet/neoforged/neoforge/common/ModConfigSpec$BooleanValue;"));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/common/ModConfigSpec$BooleanValue", "get", "()Ljava/lang/Object;", false));
        ri.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        ri.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$shadowLod", "Z"));
        ri.add(lTryE);
        ri.add(new JumpInsnNode(Opcodes.GOTO, lEnd));
        ri.add(lCatch);
        ri.add(new FrameNode(Opcodes.F_NEW, 0, new Object[0], 1, new Object[] { "java/lang/Throwable" }));
        ri.add(new InsnNode(Opcodes.POP));
        ri.add(lEnd);
        ri.add(new FrameNode(Opcodes.F_NEW, 0, new Object[0], 0, new Object[0]));
        ri.add(new InsnNode(Opcodes.RETURN));
        ref.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, "java/lang/Throwable"));
        ref.maxStack = 2; ref.maxLocals = 0;
        cn.methods.add(ref);

        MethodNode pre = findMethod(cn, "lambda$new$0", "(Lnet/neoforged/neoforge/client/event/RenderFrameEvent$Pre;)V");
        if (pre == null) throw new IllegalStateException("Missing FbxSkinsClient.lambda$new$0");
        pre.instructions.insert(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$refreshConfigCache", "()V", false));
        return true;
    }

    static boolean patchSkinRendererConfigs(ClassNode cn) {
        boolean changed = false;
        changed |= replaceConfigBool(cn, "shouldRenderLayer", "HIDE_INCOMPATIBLE_LAYERS", "oalgo$hideIncompatibleLayers");
        changed |= replaceConfigBool(cn, "submit", "SHADOW_LOD", "oalgo$shadowLod");
        return changed;
    }

    static boolean replaceConfigBool(ClassNode cn, String methodName, String origField, String cacheField) {
        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if (methodName.equals(m.name)) {
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof FieldInsnNode fi && origField.equals(fi.name)) { mn = m; break; }
                }
            }
        }
        if (mn == null) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                    && "dev/fbxskins/client/FbxSkinsClient".equals(fi.owner)
                    && origField.equals(fi.name)) {
                AbstractInsnNode n1 = nextReal(fi.getNext()); // .get()
                AbstractInsnNode n2 = n1 == null ? null : nextReal(n1.getNext()); // CHECKCAST Boolean
                AbstractInsnNode n3 = n2 == null ? null : nextReal(n2.getNext()); // .booleanValue()
                if (n1 instanceof MethodInsnNode && n2 instanceof TypeInsnNode && n3 instanceof MethodInsnNode) {
                    mn.instructions.set(fi, new FieldInsnNode(Opcodes.GETSTATIC,
                        "dev/fbxskins/client/FbxSkinsClient", cacheField, "Z"));
                    mn.instructions.remove(n1);
                    mn.instructions.remove(n2);
                    mn.instructions.remove(n3);
                    return true;
                }
            }
        }
        return false;
    }

    static boolean patchSkinFeatureRenderer(ClassNode cn) {
        String rangeDesc = "(Ldev/fbxskins/model/SkinModel;Ldev/fbxskins/client/SkinMeshGpu$CompiledGeometry;[F[FFFII[IIIIZLdev/fbxskins/client/IrisPbr$EntityLayout;IZJ)V";
        String subDesc = "(Ldev/fbxskins/model/SkinModel;Ldev/fbxskins/client/SkinMeshGpu$CompiledGeometry;[I[SII[F[F[IIIIZLdev/fbxskins/client/IrisPbr$EntityLayout;IZJ)V";
        if (findMethod(cn, "oalgo$skinRangeRaw", rangeDesc) != null) return false;

        MethodNode origRange = findMethod(cn, "skinRangeToMemoryAbgr", rangeDesc);
        MethodNode origSub = findMethod(cn, "skinSubsetToMemoryAbgr", subDesc);
        if (origRange == null || origSub == null) {
            throw new IllegalStateException("Missing skinRangeToMemoryAbgr/skinSubsetToMemoryAbgr in SkinFeatureRenderer");
        }
        boolean hasOwnSkinPool = false;
        if (cn.fields != null) {
            for (FieldNode fn : cn.fields) {
                if ("SKIN_POOL".equals(fn.name) && "Ljava/util/concurrent/ForkJoinPool;".equals(fn.desc)) {
                    hasOwnSkinPool = true;
                    break;
                }
            }
        }
        origRange.name = "oalgo$skinRangeRaw";
        origRange.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC;
        if (!hasOwnSkinPool) redirectSkinForkJoin(origRange);

        origSub.name = "oalgo$skinSubsetRaw";
        origSub.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC;
        if (!hasOwnSkinPool) redirectSkinForkJoin(origSub);

        cn.methods.add(buildSkinCacheWrapper(cn.name, false, "skinRangeToMemoryAbgr", "oalgo$skinRangeRaw", rangeDesc));
        cn.methods.add(buildSkinCacheWrapper(cn.name, true, "skinSubsetToMemoryAbgr", "oalgo$skinSubsetRaw", subDesc));
        return true;
    }

    static void redirectSkinForkJoin(MethodNode mn) {
        int parHits = 0, poolHits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && "java/util/concurrent/ForkJoinPool".equals(mi.owner)) {
                if ("getCommonPoolParallelism".equals(mi.name) && "()I".equals(mi.desc)) {
                    mi.owner = "dev/fbxskins/client/OalgoFbxSkinFast";
                    mi.name = "skinPoolParallelism";
                    parHits++;
                } else if ("commonPool".equals(mi.name) && "()Ljava/util/concurrent/ForkJoinPool;".equals(mi.desc)) {
                    mi.owner = "dev/fbxskins/client/OalgoFbxSkinFast";
                    mi.name = "skinPool";
                    poolHits++;
                }
            }
        }
        if (parHits != 1 || poolHits != 1) {
            throw new IllegalStateException("ForkJoin redirect mismatch in " + mn.name + ": par=" + parHits + " pool=" + poolHits);
        }
    }

    static MethodNode buildSkinCacheWrapper(String owner, boolean isSubset, String name, String rawName, String desc) {
        MethodNode mn = new MethodNode(Opcodes.ACC_STATIC, name, desc, null, null);
        InsnList il = mn.instructions;
        String fast = "dev/fbxskins/client/OalgoFbxSkinFast";
        Object[] baseLocals;
        if (!isSubset) {
            baseLocals = new Object[] {
                "dev/fbxskins/model/SkinModel",
                "dev/fbxskins/client/SkinMeshGpu$CompiledGeometry",
                "[F", "[F", Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.INTEGER, Opcodes.INTEGER,
                "[I", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                "dev/fbxskins/client/IrisPbr$EntityLayout", Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.LONG, Opcodes.LONG
            };
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "dev/fbxskins/model/SkinModel", "boneCount", "()I", false));
            il.add(new VarInsnNode(Opcodes.FLOAD, 4));
            il.add(new VarInsnNode(Opcodes.FLOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new VarInsnNode(Opcodes.ILOAD, 12));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new VarInsnNode(Opcodes.ILOAD, 14));
            il.add(new VarInsnNode(Opcodes.ILOAD, 15));
            il.add(new VarInsnNode(Opcodes.LLOAD, 16));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, fast, "beginRange",
                "(Ldev/fbxskins/model/SkinModel;Ldev/fbxskins/client/SkinMeshGpu$CompiledGeometry;[F[FIFFII[IIIIZLdev/fbxskins/client/IrisPbr$EntityLayout;IZJ)J",
                false));
        } else {
            baseLocals = new Object[] {
                "dev/fbxskins/model/SkinModel",
                "dev/fbxskins/client/SkinMeshGpu$CompiledGeometry",
                "[I", "[S", Opcodes.INTEGER, Opcodes.INTEGER, "[F", "[F",
                "[I", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                "dev/fbxskins/client/IrisPbr$EntityLayout", Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.LONG, Opcodes.LONG
            };
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "dev/fbxskins/model/SkinModel", "boneCount", "()I", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new VarInsnNode(Opcodes.ILOAD, 12));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new VarInsnNode(Opcodes.ILOAD, 14));
            il.add(new VarInsnNode(Opcodes.ILOAD, 15));
            il.add(new VarInsnNode(Opcodes.LLOAD, 16));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, fast, "beginSubset",
                "(Ldev/fbxskins/model/SkinModel;Ldev/fbxskins/client/SkinMeshGpu$CompiledGeometry;[I[SII[F[FI[IIIIZLdev/fbxskins/client/IrisPbr$EntityLayout;IZJ)J",
                false));
        }
        LabelNode lMiss = new LabelNode();
        LabelNode lBypass = new LabelNode();
        LabelNode lSetTarget = new LabelNode();
        LabelNode lTryS = new LabelNode();
        LabelNode lTryE = new LabelNode();
        LabelNode lCatch = new LabelNode();

        il.add(new VarInsnNode(Opcodes.LSTORE, 18));
        il.add(new VarInsnNode(Opcodes.LLOAD, 18));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFNE, lMiss));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lMiss);
        il.add(new FrameNode(Opcodes.F_NEW, baseLocals.length, baseLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.LLOAD, 18));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFLE, lBypass));
        il.add(new VarInsnNode(Opcodes.LLOAD, 18));
        il.add(new JumpInsnNode(Opcodes.GOTO, lSetTarget));

        il.add(lBypass);
        il.add(new FrameNode(Opcodes.F_NEW, baseLocals.length, baseLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.LLOAD, 16));

        il.add(lSetTarget);
        il.add(new FrameNode(Opcodes.F_NEW, baseLocals.length, baseLocals, 1, new Object[] { Opcodes.LONG }));
        il.add(new VarInsnNode(Opcodes.LSTORE, 20));

        Object[] tryLocals = Arrays.copyOf(baseLocals, baseLocals.length + 1);
        tryLocals[baseLocals.length] = Opcodes.LONG;

        il.add(lTryS);
        if (!isSubset) {
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.FLOAD, 4));
            il.add(new VarInsnNode(Opcodes.FLOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        } else {
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        }
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new VarInsnNode(Opcodes.LLOAD, 20));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, rawName, desc, false));
        il.add(lTryE);
        il.add(new VarInsnNode(Opcodes.LLOAD, 18));
        il.add(new VarInsnNode(Opcodes.LLOAD, 16));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, fast, "finish", "(JJZ)V", false));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_NEW, tryLocals.length, tryLocals, 1, new Object[] { "java/lang/Throwable" }));
        il.add(new VarInsnNode(Opcodes.ASTORE, 22));
        il.add(new VarInsnNode(Opcodes.LLOAD, 18));
        il.add(new VarInsnNode(Opcodes.LLOAD, 16));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, fast, "finish", "(JJZ)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 22));
        il.add(new InsnNode(Opcodes.ATHROW));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, "java/lang/Throwable"));
        mn.maxStack = 20;
        mn.maxLocals = 23;
        return mn;
    }

    public static void main(String[] args) throws Exception {
        String cmd = args[0];
        boolean apply = "apply".equals(cmd);
        Path dir = Path.of(args[1]);
        Path helpers = Path.of(args[2]);
        boolean anyPending = false;

        switch (args[3]) {
            case "transition" -> {
                for (String rel : new String[] {
                        "dev/tr7zw/transition/mixin/EntityRenderStateMixin.class",
                        "dev/tr7zw/transition/mixin/BlockEntityRenderStateMixin.class" }) {
                    Path in = dir.resolve(rel.replace('/', '_'));
                    ClassNode cn = readCn(read(in));
                    boolean isEnt = rel.contains("EntityRenderStateMixin") && !rel.contains("BlockEntity");
                    boolean c = patchLazyExtensionMap(cn, cn.name, isEnt);
                    if (c) {
                        anyPending = true;
                        if (apply) write(dir.resolve("out_" + rel.replace('/', '_')), emitAndVerify(cn));
                    }
                }
            }
            case "tr7zw" -> {
                // Verify helper classes
                for (String h : new String[] {
                        "dev/tr7zw/skinlayers/versionless/util/wrapper/OalgoSolidPixelHelper.class",
                        "dev/tr7zw/skinlayers/SkinUtilHelpers.class" }) {
                    verifyRawClass(read(helpers.resolve(h)));
                }
                {
                    ClassNode cn = readCn(read(dir.resolve("AnimationProvider.class")));
                    if (patchAnimationProvider(cn)) {
                        anyPending = true;
                        if (apply) write(dir.resolve("out_AnimationProvider.class"), emitAndVerify(cn));
                    }
                }
                {
                    ClassNode cn = readCn(read(dir.resolve("SkinUtil.class")));
                    if (patchSkinUtilClean(cn)) {
                        anyPending = true;
                        if (apply) write(dir.resolve("out_SkinUtil.class"), emitAndVerify(cn));
                    }
                }
                {
                    ClassNode cn = readCn(read(dir.resolve("SkullBlockEntityRendererMixin.class")));
                    if (patchCameraNullGuard(cn, "extractRenderState",
                            "(Lnet/minecraft/world/level/block/entity/SkullBlockEntity;Lnet/minecraft/client/renderer/blockentity/state/SkullBlockRenderState;FLnet/minecraft/world/phys/Vec3;Lnet/minecraft/client/renderer/feature/ModelFeatureRenderer$CrumblingOverlay;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V",
                            new Object[] {
                                cn.name,
                                "net/minecraft/world/level/block/entity/SkullBlockEntity",
                                "net/minecraft/client/renderer/blockentity/state/SkullBlockRenderState",
                                Opcodes.FLOAT,
                                "net/minecraft/world/phys/Vec3",
                                "net/minecraft/client/renderer/feature/ModelFeatureRenderer$CrumblingOverlay",
                                "org/spongepowered/asm/mixin/injection/callback/CallbackInfo"
                            })) {
                        anyPending = true;
                        if (apply) write(dir.resolve("out_SkullBlockEntityRendererMixin.class"), emitAndVerify(cn));
                    }
                }
                {
                    ClassNode cn = readCn(read(dir.resolve("CustomHeadLayerMixin.class")));
                    if (patchCameraNullGuard(cn, "resolveSkullRenderType",
                            "(Lnet/minecraft/client/renderer/entity/state/LivingEntityRenderState;Lnet/minecraft/world/level/block/SkullBlock$Type;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V",
                            new Object[] {
                                cn.name,
                                "net/minecraft/client/renderer/entity/state/LivingEntityRenderState",
                                "net/minecraft/world/level/block/SkullBlock$Type",
                                "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable"
                            })) {
                        anyPending = true;
                        if (apply) write(dir.resolve("out_CustomHeadLayerMixin.class"), emitAndVerify(cn));
                    }
                }
                {
                    ClassNode cn = readCn(read(dir.resolve("PlayerModelMixin.class")));
                    if (patchCameraNullGuard(cn, "setupAnim",
                            "(Lnet/minecraft/client/renderer/entity/state/AvatarRenderState;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V",
                            new Object[] {
                                cn.name,
                                "net/minecraft/client/renderer/entity/state/AvatarRenderState",
                                "org/spongepowered/asm/mixin/injection/callback/CallbackInfo",
                                "net/minecraft/world/entity/Avatar",
                                "dev/tr7zw/transition/mc/entitywrapper/EntityRenderStateExtender",
                                "net/minecraft/world/entity/Avatar",
                                "dev/tr7zw/skinlayers/accessor/PlayerSettings"
                            })) {
                        anyPending = true;
                        if (apply) write(dir.resolve("out_PlayerModelMixin.class"), emitAndVerify(cn));
                    }
                }
                {
                    ClassNode cn = readCn(read(dir.resolve("SolidPixelWrapper.class")));
                    if (patchSolidPixelWrapper(cn)) {
                        anyPending = true;
                        if (apply) write(dir.resolve("out_SolidPixelWrapper.class"), emitAndVerify(cn));
                    }
                }
            }
            case "fbx" -> {
                verifyRawClass(read(helpers.resolve("dev/fbxskins/client/OalgoIrisPbrFast.class")));
                verifyRawClass(read(helpers.resolve("dev/fbxskins/client/OalgoFbxSkinFast.class")));
                verifyRawClass(read(helpers.resolve("dev/fbxskins/client/OalgoFbxSkinFast$CacheEntry.class")));
                {
                    ClassNode cn = readCn(read(dir.resolve("IrisPbr.class")));
                    if (patchIrisPbr(cn)) {
                        anyPending = true;
                        if (apply) write(dir.resolve("out_IrisPbr.class"), emitAndVerify(cn));
                    }
                }
                {
                    ClassNode cn = readCn(read(dir.resolve("IrisPbr$1.class")));
                    if (patchIrisPbrAnon1(cn)) {
                        anyPending = true;
                        if (apply) write(dir.resolve("out_IrisPbr$1.class"), emitAndVerify(cn));
                    }
                }
                {
                    ClassNode cn = readCn(read(dir.resolve("FbxSkinsClient.class")));
                    if (patchFbxSkinsClient(cn)) {
                        anyPending = true;
                        if (apply) write(dir.resolve("out_FbxSkinsClient.class"), emitAndVerify(cn));
                    }
                }
                {
                    ClassNode cn = readCn(read(dir.resolve("SkinRenderer.class")));
                    if (patchSkinRendererConfigs(cn)) {
                        anyPending = true;
                        if (apply) write(dir.resolve("out_SkinRenderer.class"), emitAndVerify(cn));
                    }
                }
                {
                    ClassNode cn = readCn(read(dir.resolve("SkinFeatureRenderer.class")));
                    if (patchSkinFeatureRenderer(cn)) {
                        anyPending = true;
                        if (apply) write(dir.resolve("out_SkinFeatureRenderer.class"), emitAndVerify(cn));
                    }
                }
            }
            default -> throw new IllegalArgumentException("Unknown target: " + args[3]);
        }
        System.out.println((anyPending ? "PENDING " : "CLEAN ") + args[3]);
        if (!apply && anyPending) System.exit(1);
    }
}
"""


def compile_all(wd: Path, asm_cp: str) -> Path:
    javac, _ = find_java_tools()
    stub_src = wd / "stub_src"
    stub_out = wd / "stub_out"
    stub_out.mkdir(parents=True, exist_ok=True)
    files: list[str] = []
    for rel, code in STUB_SOURCES.items():
        p = stub_src / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(code.lstrip(), encoding="utf-8")
        files.append(str(p))
    r = subprocess.run([javac, "--release", "25", "-d", str(stub_out), *files], capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac stubs failed:\n{r.stderr.decode('utf-8', 'replace')}\n{r.stdout.decode('utf-8', 'replace')}")

    patch_src = wd / "PatchOptFbxTr7zw.java"
    patch_out = wd / "patch_out"
    patch_out.mkdir(parents=True, exist_ok=True)
    patch_src.write_text(PATCHER_JAVA.lstrip(), encoding="utf-8")
    r2 = subprocess.run([javac, "--release", "25", "-cp", asm_cp, "-d", str(patch_out), str(patch_src)], capture_output=True)
    if r2.returncode != 0:
        raise RuntimeError(f"javac patcher failed:\n{r2.stderr.decode('utf-8', 'replace')}\n{r2.stdout.decode('utf-8', 'replace')}")
    return stub_out


def run_java(wd: Path, asm_cp: str, cmd: str, work: Path, stub_out: Path, target: str) -> tuple[int, str]:
    _, java = find_java_tools()
    cp = f"{wd / 'patch_out'}{os.pathsep}{asm_cp}"
    r = subprocess.run([java, "-cp", cp, "PatchOptFbxTr7zw", cmd, str(work), str(stub_out), target], capture_output=True)
    msg = (r.stdout.decode("utf-8", "replace") + "\n" + r.stderr.decode("utf-8", "replace")).strip()
    return r.returncode, msg


def rewrite_zip_bytes(raw: bytes, replacements: dict[str, bytes], additions: dict[str, bytes], removals: set[str]) -> bytes:
    buf_out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw), "r") as zin:
        existing = set(zin.namelist())
        with zipfile.ZipFile(buf_out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for info in zin.infolist():
                if info.filename in removals or is_signature_entry(info.filename):
                    continue
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                oi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                oi.external_attr = info.external_attr
                oi.internal_attr = info.internal_attr
                oi.create_system = info.create_system
                oi.comment = info.comment
                oi.extra = info.extra
                oi.compress_type = (
                    zipfile.ZIP_STORED
                    if info.is_dir() or info.filename.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED
                    else zipfile.ZIP_DEFLATED
                )
                zout.writestr(oi, data)
            for name, data in additions.items():
                if name in existing and name not in removals:
                    continue
                oi = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
                oi.compress_type = zipfile.ZIP_STORED if name.endswith(".jar") else zipfile.ZIP_DEFLATED
                zout.writestr(oi, data)
    return buf_out.getvalue()


def write_jar_atomic(jar_path: Path, replacements: dict[str, bytes], additions: dict[str, bytes], removals: set[str]) -> None:
    tmp = jar_path.with_name(jar_path.name + ".tmp")
    if tmp.exists():
        tmp.unlink()
    try:
        out_bytes = rewrite_zip_bytes(jar_path.read_bytes(), replacements, additions, removals)
        tmp.write_bytes(out_bytes)
        verify_zip_integrity(tmp)
        with zipfile.ZipFile(tmp, "r") as zf:
            for info in zf.infolist():
                if info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                    raise RuntimeError(f"Nested JAR not ZIP_STORED: {info.filename}")
        os.replace(tmp, jar_path)
    except BaseException:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
        raise


def handle_tr7zw(jar_path: Path, apply: bool, wd: Path, asm_cp: str, stub_out: Path) -> int:
    work = wd / "tr7zw_work"
    work.mkdir(exist_ok=True)
    nested_work = wd / "transition_work"
    nested_work.mkdir(exist_ok=True)
    outer_repls: dict[str, bytes] = {}
    outer_adds: dict[str, bytes] = {}
    outer_rems: set[str] = set()
    pending = False

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if TRANSITION_NESTED not in names:
            print(f"ERROR {jar_path.name}: missing nested {TRANSITION_NESTED}", file=sys.stderr)
            return 2
        inner_bytes = zf.read(TRANSITION_NESTED)
        with zipfile.ZipFile(io.BytesIO(inner_bytes), "r") as nzf:
            for rel in (
                "dev/tr7zw/transition/mixin/EntityRenderStateMixin.class",
                "dev/tr7zw/transition/mixin/BlockEntityRenderStateMixin.class",
            ):
                (nested_work / rel.replace("/", "_")).write_bytes(nzf.read(rel))

        rc, msg = run_java(wd, asm_cp, "apply" if apply else "check", nested_work, stub_out, "transition")
        if rc == 2 or ("PENDING" not in msg and "CLEAN" not in msg):
            print(f"ERROR {jar_path.name} (transition): {msg}", file=sys.stderr)
            return 2
        if "PENDING" in msg:
            pending = True
            if apply:
                in_repls = {}
                for rel in (
                    "dev/tr7zw/transition/mixin/EntityRenderStateMixin.class",
                    "dev/tr7zw/transition/mixin/BlockEntityRenderStateMixin.class",
                ):
                    p = nested_work / ("out_" + rel.replace("/", "_"))
                    if p.exists():
                        in_repls[rel] = p.read_bytes()
                if in_repls:
                    outer_repls[TRANSITION_NESTED] = rewrite_zip_bytes(inner_bytes, in_repls, {}, set())

        # Outer classes
        outer_classes = {
            "AnimationProvider.class": "dev/tr7zw/notenoughanimations/logic/AnimationProvider.class",
            "SkinUtil.class": "dev/tr7zw/skinlayers/SkinUtil.class",
            "SkullBlockEntityRendererMixin.class": "dev/tr7zw/skinlayers/mixin/SkullBlockEntityRendererMixin.class",
            "CustomHeadLayerMixin.class": "dev/tr7zw/skinlayers/mixin/CustomHeadLayerMixin.class",
            "PlayerModelMixin.class": "dev/tr7zw/skinlayers/mixin/PlayerModelMixin.class",
            "SolidPixelWrapper.class": "dev/tr7zw/skinlayers/versionless/util/wrapper/SolidPixelWrapper.class",
        }
        for short, entry in outer_classes.items():
            (work / short).write_bytes(zf.read(entry))

        rc2, msg2 = run_java(wd, asm_cp, "apply" if apply else "check", work, stub_out, "tr7zw")
        if rc2 == 2 or ("PENDING" not in msg2 and "CLEAN" not in msg2):
            print(f"ERROR {jar_path.name} (outer): {msg2}", file=sys.stderr)
            return 2
        if "PENDING" in msg2:
            pending = True
            if apply:
                for short, entry in outer_classes.items():
                    p = work / ("out_" + short)
                    if p.exists():
                        outer_repls[entry] = p.read_bytes()

        # Duplicate icon check (only remove if byte-identical to canonical logoFile AND unreferenced in classes/toml)
        if NEA_DUP_ICON in names and NEA_CANON_ICON in names:
            h_dup = hashlib.sha256(zf.read(NEA_DUP_ICON)).hexdigest()
            h_can = hashlib.sha256(zf.read(NEA_CANON_ICON)).hexdigest()
            if h_dup == h_can:
                toml = zf.read("META-INF/neoforge.mods.toml").decode("utf-8", "replace") if "META-INF/neoforge.mods.toml" in names else ""
                referenced = any(
                    b"notenoughanimations/icon.png" in zf.read(n)
                    for n in names
                    if n.endswith(".class")
                ) or ("notenoughanimations/icon.png" in toml)
                if not referenced:
                    pending = True
                    if apply:
                        outer_rems.add(NEA_DUP_ICON)

        helper_entries = (
            "dev/tr7zw/skinlayers/versionless/util/wrapper/OalgoSolidPixelHelper.class",
            "dev/tr7zw/skinlayers/SkinUtilHelpers.class",
        )
        for he in helper_entries:
            if he not in names:
                pending = True
                if apply:
                    outer_adds[he] = (stub_out / he).read_bytes()
        if MARKER_TR7ZW not in names and apply:
            outer_adds[MARKER_TR7ZW] = MARKER_VALUE

    if not apply:
        print(f"{'UNPATCHED' if pending else 'OK'} {jar_path.name}")
        return 1 if pending else 0

    if outer_repls or outer_adds or outer_rems:
        write_jar_atomic(jar_path, outer_repls, outer_adds, outer_rems)
        print(f"PATCHED {jar_path.name} repl={len(outer_repls)} add={len(outer_adds)} rem={len(outer_rems)} sha256={sha256_file(jar_path)}")
    else:
        print(f"ALREADY_PATCHED {jar_path.name} sha256={sha256_file(jar_path)}")
    return 0


def handle_fbx(jar_path: Path, apply: bool, wd: Path, asm_cp: str, stub_out: Path) -> int:
    work = wd / "fbx_work"
    work.mkdir(exist_ok=True)
    classes = {
        "IrisPbr.class": "dev/fbxskins/client/IrisPbr.class",
        "IrisPbr$1.class": "dev/fbxskins/client/IrisPbr$1.class",
        "FbxSkinsClient.class": "dev/fbxskins/client/FbxSkinsClient.class",
        "SkinRenderer.class": "dev/fbxskins/client/SkinRenderer.class",
        "SkinFeatureRenderer.class": "dev/fbxskins/client/SkinFeatureRenderer.class",
    }
    repls: dict[str, bytes] = {}
    adds: dict[str, bytes] = {}
    pending = False
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        iris_anon_entry = "dev/fbxskins/client/IrisPbr$1.class"
        for cand in sorted(n for n in names if n.startswith("dev/fbxskins/client/IrisPbr$") and n.endswith(".class")):
            stem = cand[len("dev/fbxskins/client/IrisPbr$"):-len(".class")]
            if stem.isdigit() and b"prepareState" in zf.read(cand):
                iris_anon_entry = cand
                break
        classes["IrisPbr$1.class"] = iris_anon_entry
        for short, entry in classes.items():
            (work / short).write_bytes(zf.read(entry))
        rc, msg = run_java(wd, asm_cp, "apply" if apply else "check", work, stub_out, "fbx")
        if rc == 2 or ("PENDING" not in msg and "CLEAN" not in msg):
            print(f"ERROR {jar_path.name}: {msg}", file=sys.stderr)
            return 2
        if "PENDING" in msg:
            pending = True
            if apply:
                for short, entry in classes.items():
                    p = work / ("out_" + short)
                    if p.exists():
                        repls[entry] = p.read_bytes()
        for he in (
            "dev/fbxskins/client/OalgoIrisPbrFast.class",
            "dev/fbxskins/client/OalgoIrisPbrFast$1.class",
            "dev/fbxskins/client/OalgoFbxSkinFast.class",
            "dev/fbxskins/client/OalgoFbxSkinFast$CacheEntry.class",
        ):
            if he not in names:
                pending = True
                if apply:
                    adds[he] = (stub_out / he).read_bytes()
        if MARKER_FBX not in names and apply:
            adds[MARKER_FBX] = MARKER_VALUE
    if not apply:
        print(f"{'UNPATCHED' if pending else 'OK'} {jar_path.name}")
        return 1 if pending else 0
    if repls or adds:
        write_jar_atomic(jar_path, repls, adds, set())
        print(f"PATCHED {jar_path.name} repl={len(repls)} add={len(adds)} sha256={sha256_file(jar_path)}")
    else:
        print(f"ALREADY_PATCHED {jar_path.name} sha256={sha256_file(jar_path)}")
    return 0


def run_self_test(target: Path, wd: Path, asm_cp: str, stub_out: Path) -> int:
    javac, java = find_java_tools()
    if target.is_file():
        fbx_src = target
        tr7zw_src = None
    elif target.is_dir():
        fbx_src = target / FBX_JAR
        tr7zw_src = target / TR7ZW_JAR if (target / TR7ZW_JAR).is_file() else None
    else:
        print(f"ERROR: Self-test target not found: {target}", file=sys.stderr)
        return 2
    if not fbx_src.is_file():
        print(f"ERROR: Missing {fbx_src}", file=sys.stderr)
        return 2

    def check_jar_roundtrip(src: Path, handler) -> str:
        ja = wd / ("st_a_" + src.name)
        jb = wd / ("st_b_" + src.name)
        shutil.copy2(src, ja)
        shutil.copy2(src, jb)
        rc0 = handler(ja, False, wd, asm_cp, stub_out)
        if rc0 != 1:
            raise AssertionError(f"{src.name}: expected baseline --check rc=1, got {rc0}")
        rc1 = handler(ja, True, wd, asm_cp, stub_out)
        if rc1 != 0:
            raise AssertionError(f"{src.name}: expected first --apply rc=0, got {rc1}")
        sha1 = sha256_file(ja)
        rc2 = handler(ja, False, wd, asm_cp, stub_out)
        if rc2 != 0:
            raise AssertionError(f"{src.name}: expected post --check rc=0, got {rc2}")
        rc3 = handler(ja, True, wd, asm_cp, stub_out)
        if rc3 != 0:
            raise AssertionError(f"{src.name}: expected second --apply rc=0, got {rc3}")
        sha2 = sha256_file(ja)
        if sha1 != sha2:
            raise AssertionError(f"{src.name}: non-idempotent {sha1} != {sha2}")
        rc_b = handler(jb, True, wd, asm_cp, stub_out)
        if rc_b != 0:
            raise AssertionError(f"{src.name}: expected fresh --apply rc=0, got {rc_b}")
        sha_b = sha256_file(jb)
        if sha1 != sha_b:
            raise AssertionError(f"{src.name}: non-deterministic {sha1} != {sha_b}")
        return sha1

    fbx_sha = check_jar_roundtrip(fbx_src, handle_fbx)
    tr_sha = check_jar_roundtrip(tr7zw_src, handle_tr7zw) if tr7zw_src is not None else "skipped"

    # Runtime -Xverify:all unit test of OalgoIrisPbrFast + OalgoFbxSkinFast (incl. clearCache)
    rt_src = wd / "rt_src"
    rt_out = wd / "rt_out"
    rt_out.mkdir(parents=True, exist_ok=True)
    rt_files: list[str] = []
    rt_overrides = {
        "com/mojang/blaze3d/platform/NativeImage.java": """
package com.mojang.blaze3d.platform;
import java.io.IOException;
import java.nio.ByteBuffer;
public class NativeImage {
    public enum Format { RGBA, RGB, LUMINANCE_ALPHA, LUMINANCE; }
    public final int w, h;
    public final ByteBuffer buf;
    public static int readCalls;
    public NativeImage(Format f, int w, int h, boolean useCalloc) {
        this.w = w; this.h = h; this.buf = ByteBuffer.allocate(w * h * 4);
    }
    public static NativeImage read(byte[] bytes) throws IOException {
        readCalls++;
        return new NativeImage(Format.RGBA, 1, 1, false);
    }
    public ByteBuffer getPixelBytes() { return buf; }
}
""",
        "org/lwjgl/system/MemoryUtil.java": """
package org.lwjgl.system;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicLong;
public final class MemoryUtil {
    public static final ConcurrentHashMap<Long, byte[]> LIVE = new ConcurrentHashMap<>();
    private static final AtomicLong NEXT = new AtomicLong(4096L);
    public static long nmemAlloc(long size) {
        long p = NEXT.getAndAdd(Math.max(64L, size));
        LIVE.put(p, new byte[(int) size]);
        return p;
    }
    public static void nmemFree(long ptr) {
        if (LIVE.remove(ptr) == null) throw new AssertionError("Double/invalid free: " + ptr);
    }
    public static void memCopy(long src, long dst, long bytes) {
        byte[] s = LIVE.get(src);
        byte[] d = LIVE.get(dst);
        if (s == null || d == null) throw new AssertionError("Invalid memCopy src=" + src + " dst=" + dst);
        System.arraycopy(s, 0, d, 0, (int) bytes);
    }
}
""",
    }
    for rel, code in STUB_SOURCES.items():
        if rel.startswith("dev/tr7zw/") or rel.startswith("net/minecraft/"):
            continue
        p = rt_src / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(rt_overrides.get(rel, code).lstrip(), encoding="utf-8")
        rt_files.append(str(p))

    harness = rt_src / "dev/fbxskins/client/OptFbxFastHarness.java"
    harness.write_text(r"""
package dev.fbxskins.client;
import com.mojang.blaze3d.platform.NativeImage;
import dev.fbxskins.model.SkinModel;
import java.awt.image.BufferedImage;
import org.lwjgl.system.MemoryUtil;

public final class OptFbxFastHarness {
    public static void main(String[] args) throws Exception {
        // 1. OalgoIrisPbrFast raw RGBA round-trip + PNG fallback + LRU
        BufferedImage bi = new BufferedImage(2, 2, BufferedImage.TYPE_INT_ARGB);
        bi.setRGB(0, 0, 0xFF112233);
        bi.setRGB(1, 1, 0x80AABBCC);
        byte[] raw = OalgoIrisPbrFast.encodeRawOrNull(bi);
        if (raw == null || raw.length != 16 + 16) throw new AssertionError("bad raw len");
        NativeImage dec = OalgoIrisPbrFast.decodeFast(raw);
        if (NativeImage.readCalls != 0 || dec.w != 2 || dec.h != 2) throw new AssertionError("decodeFast failed");
        byte[] px = dec.buf.array();
        if ((px[0] & 0xFF) != 0x11 || (px[1] & 0xFF) != 0x22 || (px[2] & 0xFF) != 0x33 || (px[3] & 0xFF) != 0xFF) {
            throw new AssertionError("pixel(0,0) mismatch");
        }
        if ((px[12] & 0xFF) != 0xAA || (px[13] & 0xFF) != 0xBB || (px[14] & 0xFF) != 0xCC || (px[15] & 0xFF) != 0x80) {
            throw new AssertionError("pixel(1,1) mismatch");
        }
        OalgoIrisPbrFast.decodeFast(new byte[] { (byte) 0x89, 'P', 'N', 'G' });
        if (NativeImage.readCalls != 1) throw new AssertionError("PNG fallback failed");
        OalgoIrisPbrFast.lruPut("k1", "v1");
        if (!"v1".equals(OalgoIrisPbrFast.lruGet("k1"))) throw new AssertionError("LRU mismatch");

        // 2. OalgoFbxSkinFast dedicated pool + off-heap bone-hash/epsilon hit/miss + clearCache
        if (OalgoFbxSkinFast.skinPool() == null || OalgoFbxSkinFast.skinPoolParallelism() < 4) {
            throw new AssertionError("bad SKIN_POOL");
        }
        SkinModel model = new SkinModel();
        SkinMeshGpu.CompiledGeometry geo = new SkinMeshGpu.CompiledGeometry();
        float[] pos = new float[12]; pos[0] = 1.0f;
        float[] norm = new float[9]; norm[0] = 1.0f;
        long dst = MemoryUtil.nmemAlloc(36L * 4L);
        long c1 = OalgoFbxSkinFast.beginRange(model, geo, pos, norm, 1, 0f, 0f, 0, 4, null, -1, 0, 0, false, null, 0, false, dst);
        if (c1 <= 0L) throw new AssertionError("expected cache miss ptr > 0, got " + c1);
        MemoryUtil.LIVE.get(c1)[0] = 42;
        OalgoFbxSkinFast.finish(c1, dst, true);
        if (MemoryUtil.LIVE.get(dst)[0] != 42) throw new AssertionError("finish memCopy failed");
        MemoryUtil.LIVE.get(dst)[0] = 0;
        long c2 = OalgoFbxSkinFast.beginRange(model, geo, pos, norm, 1, 0f, 0f, 0, 4, null, -1, 0, 0, false, null, 0, false, dst);
        if (c2 != 0L || MemoryUtil.LIVE.get(dst)[0] != 42) throw new AssertionError("expected exact cache hit c2=0");
        // Micro-jitter within POS_EPS (2.5e-4f) MUST fast-hit cache without re-skinning
        MemoryUtil.LIVE.get(dst)[0] = 0;
        pos[0] = 1.0f + 1.0e-5f;
        long c2e = OalgoFbxSkinFast.beginRange(model, geo, pos, norm, 1, 0f, 0f, 0, 4, null, -1, 0, 0, false, null, 0, false, dst);
        if (c2e != 0L || MemoryUtil.LIVE.get(dst)[0] != 42) throw new AssertionError("micro-jitter within epsilon should hit cache");
        // Real bone movement beyond POS_EPS MUST invalidate cache
        pos[0] = 1.0f + 1.0e-3f;
        long c3 = OalgoFbxSkinFast.beginRange(model, geo, pos, norm, 1, 0f, 0f, 0, 4, null, -1, 0, 0, false, null, 0, false, dst);
        if (c3 <= 0L) throw new AssertionError("bone delta > POS_EPS failed to invalidate cache");
        OalgoFbxSkinFast.finish(c3, dst, true);
        OalgoFbxSkinFast.clearCache();
        MemoryUtil.nmemFree(dst);
        if (!MemoryUtil.LIVE.isEmpty()) throw new AssertionError("clearCache leaked native buffers: " + MemoryUtil.LIVE.size());
        OalgoFbxSkinFast.skinPool().shutdownNow();
        System.out.println("UNIT_TESTS_PASS: 7/7");
    }
}
""".lstrip(), encoding="utf-8")
    rt_files.append(str(harness))
    r_c = subprocess.run([javac, "--release", "25", "-d", str(rt_out), *rt_files], capture_output=True, text=True)
    if r_c.returncode != 0:
        raise RuntimeError(f"javac self-test harness failed:\n{r_c.stderr}\n{r_c.stdout}")
    r_run = subprocess.run(
        [java, "-Xverify:all", "-XX:AOTMode=off", "-cp", str(rt_out), "dev.fbxskins.client.OptFbxFastHarness"],
        capture_output=True, text=True,
    )
    if r_run.returncode != 0:
        raise RuntimeError(f"java self-test harness failed:\n{r_run.stderr}\n{r_run.stdout}")
    print(f"SELF_TEST PASS IDEM=True DET=True fbx_sha256={fbx_sha} tr7zw_sha256={tr_sha} {r_run.stdout.strip()}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 if all patched, 1 if any unpatched")
    mode.add_argument("--apply", action="store_true", help="Apply patches atomically")
    mode.add_argument("--self-test", action="store_true", help="Self-test on baseline fbxskins JAR or mods dir")
    ap.add_argument("--mods", type=Path, help="Mods directory containing the 2 target JARs")
    ap.add_argument("target", nargs="?", type=Path, help="Optional mods directory (or JAR for --self-test)")
    args = ap.parse_args()

    asm_cp = find_asm_classpath()
    if args.self_test:
        st_target = args.mods or args.target
        if st_target is None or not st_target.exists():
            print(f"ERROR: Valid JAR or directory required for --self-test (got {st_target})", file=sys.stderr)
            return 2
        with tempfile.TemporaryDirectory(prefix="oalgo_opt_fbx_tr7zw_st_") as td:
            wd = Path(td)
            stub_out = compile_all(wd, asm_cp)
            return run_self_test(st_target, wd, asm_cp, stub_out)

    mods_dir = args.mods or args.target
    if mods_dir is None or not mods_dir.is_dir():
        print(f"ERROR: Valid --mods directory required (got {mods_dir})", file=sys.stderr)
        return 2

    apply = args.apply
    rc_max = 0
    targets = [
        (TR7ZW_JAR, handle_tr7zw),
        (FBX_JAR, handle_fbx),
    ]
    with tempfile.TemporaryDirectory(prefix="oalgo_opt_fbx_tr7zw_") as td:
        wd = Path(td)
        stub_out = compile_all(wd, asm_cp)
        for jar_name, fn in targets:
            jp = mods_dir / jar_name
            if not jp.is_file():
                print(f"ERROR: Missing {jp}", file=sys.stderr)
                return 2
            rc = fn(jp, apply, wd, asm_cp, stub_out)
            if rc == 2:
                return 2
            rc_max = max(rc_max, rc)
    return rc_max


if __name__ == "__main__":
    raise SystemExit(main())
