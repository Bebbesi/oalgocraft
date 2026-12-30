#!/usr/bin/env python3
"""Deterministic, idempotent ASM bytecode patcher for Iris 1.12.5+mc26.4.1 VRAM optimizations.

Fixes & optimizations (zero visual regression, zero shaderpack hardcoding):
1. `net/irisshaders/iris/Iris.class` + `net/irisshaders/iris/pbr/loader/AtlasPBRLoader.class`:
   - In `Iris.setShadersDisabled()`: calls `PBRTextureManager.INSTANCE.clear()` and
     `AtlasPBRLoader.oalgo$clearPbrIndexCache()` so toggling shaders OFF (F8) immediately
     frees 100% of `_n`/`_s` LabPBR atlases and standalone PBR textures from VRAM
     (2,944 MiB at 16384x16384x2 blocks + 8192x4096x0 items; 928 MiB at 8192x8192x2 blocks).
     Option reloads while shaders stay ON do NOT call `setShadersDisabled()`, preserving
     instant reloads.
   - In `AtlasPBRLoader.load(...)`: clamps `maxLevel = Math.min(maxLevel, 2)` so PBR atlases
     never allocate mip 3/4 even if Video Settings raises the mipmap slider.
2. `net/irisshaders/iris/targets/RenderTarget$Builder.class` + `RenderTarget.class`:
   - `oalgo$mipmapsAllowed` (default `true` for external callers; set explicitly by
     `RenderTargets.create` and `ShadowRenderTargets.create`): allocates `mipLevels = 1`
     instead of full 11-13 level mipmap pyramids (+33.3% VRAM) for targets that never
     enable mipmaps.
   - Lazy `altGpuTexture` ping-pong allocation (`oalgo$altAllocated`, default `false`):
     `resizeGpuTextures` allocates `mainGpuTexture` only; `altGpuTexture` (50% of target
     VRAM) is allocated only when `oalgo$ensureAltAllocated()` is invoked (by
     `RenderFramebuffer.addColorAttachment(..., true)`, `WorldRenderTargets.<init>`,
     `ShadowRenderTargets.oalgo$markAltFromProgramSet`, or defensive fallback in
     `getTextureView(true, ...)`).
   - Null-safe `closeGpuTextures()` and safe guards in `generateMipmaps(boolean)`.
3. `net/irisshaders/iris/targets/RenderTargets.class` + `WorldRenderTargets.class` +
   `ShadowRenderTargets.class` + `RenderFramebuffer.class` + `ClearPassCreator.class` +
   `IrisRenderingPipeline.class`:
   - `IrisRenderingPipeline.<init>` calls `renderTargets.oalgo$initMipmapTargets(programSet)`
     immediately after constructing `RenderTargets` (scans Begin/Prepare/Deferred/Composite
     + Final `ProgramDirectives.getMipmappedBuffers()`) and
     `shadowRenderTargets.oalgo$markAltFromProgramSet(programSet)` before creating shadow
     clear passes (enables shadow `alt` allocation only if a `ShadowComposite` fragment
     shader exists).
   - `RenderTargets.create(int)` and `ShadowRenderTargets.create(int)` pass exact mipmap
     flags into `RenderTarget$Builder.oalgo$setMipmapsAllowed(boolean)`.
   - `WorldRenderTargets.<init>` marks `opaque` and `translucent` flipped indices for `alt`.
   - `RenderFramebuffer.addColorAttachment(int, RenderTarget, boolean)` ensures `alt` is
     allocated whenever `isAlt == true`.
   - `ClearPassCreator` filters `alt` clear drawBuffers to targets with `oalgo$hasAlt()`,
     skipping empty `alt` clear passes completely.

ASM invariants:
- `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY (never `COMPUTE_FRAMES` / `EXPAND_FRAMES`).
- Transplanted helper methods are compiled by `javac` so stack map frames are exact.
- Strips `.SF/.RSA/.DSA/.EC`, preserves `ZIP_STORED` on `META-INF/jarjar/*.jar` and dirs.
- Deterministic ZIP timestamps (`1980-01-01 00:00:00`), sorted entries, atomic replace.
- Exit codes: `--check` -> 0=patched, 1=needs patch, 2=error/precondition mismatch.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import pathlib
import subprocess
import sys
import tempfile
import zipfile

from jar_tools import find_asm_jars, find_java_tool, is_signature_entry

ZIP_DT = (1980, 1, 1, 0, 0, 0)
MARKER_FIELD = b"oalgo$irisVramPatched"
TARGET_IRIS = "net/irisshaders/iris/Iris.class"

ALL_TARGETS = (
    "net/irisshaders/iris/Iris.class",
    "net/irisshaders/iris/pbr/loader/AtlasPBRLoader.class",
    "net/irisshaders/iris/targets/RenderTarget$Builder.class",
    "net/irisshaders/iris/targets/RenderTarget.class",
    "net/irisshaders/iris/targets/RenderFramebuffer.class",
    "net/irisshaders/iris/targets/RenderTargets.class",
    "net/irisshaders/iris/targets/WorldRenderTargets.class",
    "net/irisshaders/iris/shadows/ShadowRenderTargets.class",
    "net/irisshaders/iris/targets/ClearPassCreator.class",
    "net/irisshaders/iris/pipeline/IrisRenderingPipeline.class",
)

# Minimal compile-only stubs so Temurin javac produces 100% valid bytecode + StackMapTable
# frames for every transplanted method. Zero stub classes are written into the target JAR.
STUB_SOURCES: dict[str, str] = {
    "com/mojang/renderpearl/api/GpuFormat.java": "package com.mojang.renderpearl.api; public enum GpuFormat { RGBA8_UNORM }\n",
    "com/mojang/renderpearl/api/textures/GpuTexture.java": """package com.mojang.renderpearl.api.textures;
import com.mojang.renderpearl.api.GpuFormat;
public interface GpuTexture extends AutoCloseable {
    int usage();
    GpuFormat getFormat();
    int getMipLevels();
    void close();
}
""",
    "com/mojang/renderpearl/api/textures/GpuTextureView.java": """package com.mojang.renderpearl.api.textures;
public interface GpuTextureView extends AutoCloseable { void close(); }
""",
    "com/mojang/renderpearl/api/device/GpuDevice.java": """package com.mojang.renderpearl.api.device;
import com.mojang.renderpearl.api.GpuFormat;
import com.mojang.renderpearl.api.textures.GpuTexture;
import com.mojang.renderpearl.api.textures.GpuTextureView;
public interface GpuDevice {
    GpuTexture createTexture(String label, int usage, GpuFormat fmt, int w, int h, int d, int mips);
    GpuTextureView createTextureView(GpuTexture tex);
    GpuTextureView createTextureView(GpuTexture tex, int baseMip, int mipCount);
}
""",
    "com/mojang/blaze3d/systems/RenderSystem.java": """package com.mojang.blaze3d.systems;
import com.mojang.renderpearl.api.device.GpuDevice;
public class RenderSystem { public static GpuDevice getDevice() { return null; } }
""",
    "net/irisshaders/iris/gl/texture/InternalTextureFormat.java": """package net.irisshaders.iris.gl.texture;
import com.mojang.renderpearl.api.GpuFormat;
public class InternalTextureFormat { public GpuFormat toGpuFormat() { return null; } }
""",
    "net/irisshaders/iris/backend/RenderBackend.java": """package net.irisshaders.iris.backend;
import com.mojang.renderpearl.api.GpuFormat;
import com.mojang.renderpearl.api.textures.GpuTexture;
public interface RenderBackend {
    GpuFormat getRenderTargetFormat(GpuFormat fmt);
    int getMipmapUsage(GpuFormat fmt);
    void generateMipmaps(GpuTexture tex, boolean linear);
}
""",
    "net/irisshaders/iris/Iris.java": """package net.irisshaders.iris;
import net.irisshaders.iris.backend.RenderBackend;
public class Iris { public static RenderBackend getRenderBackend() { return null; } }
""",
    "net/irisshaders/iris/pbr/texture/PBRTextureManager.java": """package net.irisshaders.iris.pbr.texture;
public class PBRTextureManager {
    public static final PBRTextureManager INSTANCE = null;
    public void clear() {}
}
""",
    "net/irisshaders/iris/pbr/loader/AtlasPBRLoader.java": """package net.irisshaders.iris.pbr.loader;
public class AtlasPBRLoader {
    private static volatile Object[] oalgo$pbrIndexCache;
    private static final Object oalgo$pbrIndexLock = new Object();
    public static void oalgo$clearPbrIndexCache() {
        synchronized (oalgo$pbrIndexLock) {
            oalgo$pbrIndexCache = null;
        }
    }
}
""",
    "net/irisshaders/iris/shaderpack/loading/ProgramArrayId.java": """package net.irisshaders.iris.shaderpack.loading;
public enum ProgramArrayId { Setup, Begin, ShadowComposite, Prepare, Deferred, Composite }
""",
    "net/irisshaders/iris/shaderpack/loading/ProgramId.java": """package net.irisshaders.iris.shaderpack.loading;
public enum ProgramId { Final }
""",
    "com/google/common/collect/ImmutableSet.java": """package com.google.common.collect;
import java.util.AbstractSet;
import java.util.Iterator;
public abstract class ImmutableSet<E> extends AbstractSet<E> {
    @Override public abstract Iterator<E> iterator();
    @Override public abstract int size();
}
""",
    "net/irisshaders/iris/shaderpack/properties/ProgramDirectives.java": """package net.irisshaders.iris.shaderpack.properties;
import com.google.common.collect.ImmutableSet;
public class ProgramDirectives {
    public ImmutableSet<Integer> getMipmappedBuffers() { return null; }
}
""",
    "net/irisshaders/iris/shaderpack/programs/ProgramSource.java": """package net.irisshaders.iris.shaderpack.programs;
import java.util.Optional;
import net.irisshaders.iris.shaderpack.properties.ProgramDirectives;
public class ProgramSource {
    public ProgramDirectives getDirectives() { return null; }
    public Optional<String> getFragmentSource() { return Optional.empty(); }
}
""",
    "net/irisshaders/iris/shaderpack/programs/ProgramSet.java": """package net.irisshaders.iris.shaderpack.programs;
import java.util.Optional;
import net.irisshaders.iris.shaderpack.loading.ProgramArrayId;
import net.irisshaders.iris.shaderpack.loading.ProgramId;
public class ProgramSet {
    public ProgramSource[] getComposite(ProgramArrayId id) { return null; }
    public Optional<ProgramSource> get(ProgramId id) { return Optional.empty(); }
}
""",
    "net/irisshaders/iris/targets/RenderTarget.java": """package net.irisshaders.iris.targets;
import com.mojang.blaze3d.systems.RenderSystem;
import com.mojang.renderpearl.api.GpuFormat;
import com.mojang.renderpearl.api.device.GpuDevice;
import com.mojang.renderpearl.api.textures.GpuTexture;
import com.mojang.renderpearl.api.textures.GpuTextureView;
import net.irisshaders.iris.Iris;
import net.irisshaders.iris.backend.RenderBackend;
import net.irisshaders.iris.gl.texture.InternalTextureFormat;

public class RenderTarget {
    public static final int USAGE_STORAGE = 1048576;
    private InternalTextureFormat internalFormat;
    private String name;
    private boolean allowsLinear;
    private boolean storage;
    private GpuTexture mainGpuTexture;
    private GpuTexture altGpuTexture;
    private GpuTextureView mainView;
    private GpuTextureView altView;
    private GpuTextureView mainMipView;
    private GpuTextureView altMipView;
    private int width;
    private int height;
    private boolean isValid;
    private boolean mipmapsOnAlt;
    private boolean mipmapsOnMain;
    private boolean oalgo$mipmapsAllowed;
    private boolean oalgo$altAllocated;

    private void requireValid() {}

    public boolean oalgo$hasAlt() {
        return this.oalgo$altAllocated;
    }

    public boolean oalgo$mipmapsAllowed() {
        return this.oalgo$mipmapsAllowed;
    }

    public void oalgo$ensureAltAllocated() {
        if (this.oalgo$altAllocated) {
            return;
        }
        this.requireValid();
        GpuTexture m = this.mainGpuTexture;
        if (m == null) {
            this.oalgo$altAllocated = true;
            return;
        }
        GpuDevice dev = RenderSystem.getDevice();
        GpuTexture a = null;
        GpuTextureView av = null;
        GpuTextureView amv = null;
        try {
            a = dev.createTexture(this.name + " Alt", m.usage(), m.getFormat(), this.width, this.height, 1, m.getMipLevels());
            av = dev.createTextureView(a, 0, 1);
            amv = dev.createTextureView(a);
        } catch (RuntimeException | Error ex) {
            if (amv != null) amv.close();
            if (av != null) av.close();
            if (a != null) a.close();
            throw new IllegalStateException(
                    "Failed to create alt composite render target " + this.name
                    + " (" + this.internalFormat + " -> " + m.getFormat()
                    + ", " + this.width + "x" + this.height + "x" + m.getMipLevels() + ")",
                    ex);
        }
        this.altGpuTexture = a;
        this.altView = av;
        this.altMipView = amv;
        this.mipmapsOnAlt = false;
        this.oalgo$altAllocated = true;
    }

    private void resizeGpuTextures(int w, int h) {
        RenderBackend backend = Iris.getRenderBackend();
        GpuFormat gpuFormat = backend.getRenderTargetFormat(this.internalFormat.toGpuFormat());
        int mipLevels = this.oalgo$mipmapsAllowed
                ? (32 - Integer.numberOfLeadingZeros(Math.max(w, h)))
                : 1;
        int usage = (this.storage ? USAGE_STORAGE : 0) | 8 | 4 | 2 | 1;
        if (mipLevels > 1) {
            usage |= backend.getMipmapUsage(gpuFormat);
        }
        boolean allocAlt = this.oalgo$altAllocated;
        GpuTexture mTex = null;
        GpuTexture aTex = null;
        GpuTextureView mView = null;
        GpuTextureView aView = null;
        GpuTextureView mMip = null;
        GpuTextureView aMip = null;
        try {
            GpuDevice dev = RenderSystem.getDevice();
            mTex = dev.createTexture(this.name + " Main", usage, gpuFormat, w, h, 1, mipLevels);
            if (allocAlt) {
                aTex = dev.createTexture(this.name + " Alt", usage, gpuFormat, w, h, 1, mipLevels);
            }
            mView = dev.createTextureView(mTex, 0, 1);
            if (allocAlt) {
                aView = dev.createTextureView(aTex, 0, 1);
            }
            mMip = dev.createTextureView(mTex);
            if (allocAlt) {
                aMip = dev.createTextureView(aTex);
            }
        } catch (RuntimeException | Error ex) {
            if (aMip != null) aMip.close();
            if (mMip != null) mMip.close();
            if (aView != null) aView.close();
            if (mView != null) mView.close();
            if (aTex != null) aTex.close();
            if (mTex != null) mTex.close();
            throw new IllegalStateException(
                    "Failed to create composite render target " + this.name
                    + " (" + this.internalFormat + " -> " + gpuFormat
                    + ", " + w + "x" + h + "x" + mipLevels + ")",
                    ex);
        }
        this.closeGpuTextures();
        this.mainGpuTexture = mTex;
        this.altGpuTexture = aTex;
        this.mainView = mView;
        this.altView = aView;
        this.mainMipView = mMip;
        this.altMipView = aMip;
        this.mipmapsOnMain = false;
        this.mipmapsOnAlt = false;
    }

    private void closeGpuTextures() {
        if (this.mainView == null && this.altView == null
                && this.mainGpuTexture == null && this.altGpuTexture == null) {
            return;
        }
        if (this.mainMipView != null) this.mainMipView.close();
        if (this.altMipView != null) this.altMipView.close();
        if (this.mainView != null) this.mainView.close();
        if (this.altView != null) this.altView.close();
        if (this.mainGpuTexture != null) this.mainGpuTexture.close();
        if (this.altGpuTexture != null) this.altGpuTexture.close();
        this.mainMipView = null;
        this.altMipView = null;
        this.mainView = null;
        this.altView = null;
        this.mainGpuTexture = null;
        this.altGpuTexture = null;
    }

    public GpuTextureView getTextureView(boolean alt, boolean mip) {
        this.requireValid();
        if (alt) {
            if (!this.oalgo$altAllocated) {
                this.oalgo$ensureAltAllocated();
            }
            return mip ? this.altMipView : this.altView;
        }
        return mip ? this.mainMipView : this.mainView;
    }

    public void generateMipmaps(boolean alt) {
        this.requireValid();
        if (alt && !this.oalgo$altAllocated) {
            return;
        }
        GpuTexture tex = alt ? this.altGpuTexture : this.mainGpuTexture;
        if (tex == null || tex.getMipLevels() <= 1) {
            return;
        }
        Iris.getRenderBackend().generateMipmaps(tex, this.allowsLinear);
        this.turnOnMips(alt);
    }

    public void turnOnMips(boolean alt) {}

    public static class Builder {
        private boolean oalgo$mipmapsAllowed;
        public Builder oalgo$setMipmapsAllowed(boolean allowed) {
            this.oalgo$mipmapsAllowed = allowed;
            return this;
        }
    }
}
""",
    "net/irisshaders/iris/targets/RenderTargets.java": """package net.irisshaders.iris.targets;
import java.util.BitSet;
import java.util.Optional;
import java.util.Set;
import net.irisshaders.iris.shaderpack.loading.ProgramArrayId;
import net.irisshaders.iris.shaderpack.loading.ProgramId;
import net.irisshaders.iris.shaderpack.programs.ProgramSet;
import net.irisshaders.iris.shaderpack.programs.ProgramSource;
import net.irisshaders.iris.shaderpack.properties.ProgramDirectives;

public class RenderTargets {
    private RenderTarget[] targets;
    private BitSet oalgo$mipmappedTargets;
    private BitSet oalgo$altPreRequested;

    public RenderTarget get(int index) { return null; }

    public void oalgo$initMipmapTargets(ProgramSet programSet) {
        BitSet bits = new BitSet(32);
        if (programSet != null) {
            ProgramArrayId[] stages = new ProgramArrayId[] {
                ProgramArrayId.Begin,
                ProgramArrayId.Prepare,
                ProgramArrayId.Deferred,
                ProgramArrayId.Composite
            };
            for (int s = 0; s < stages.length; s++) {
                ProgramSource[] arr = programSet.getComposite(stages[s]);
                if (arr != null) {
                    for (int i = 0; i < arr.length; i++) {
                        ProgramSource ps = arr[i];
                        if (ps != null) {
                            ProgramDirectives dir = ps.getDirectives();
                            if (dir != null) {
                                Set<Integer> mips = dir.getMipmappedBuffers();
                                if (mips != null) {
                                    for (Integer idx : mips) {
                                        if (idx != null && idx.intValue() >= 0) {
                                            bits.set(idx.intValue());
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
            Optional<ProgramSource> fin = programSet.get(ProgramId.Final);
            if (fin != null && fin.isPresent()) {
                ProgramDirectives dir = fin.get().getDirectives();
                if (dir != null) {
                    Set<Integer> mips = dir.getMipmappedBuffers();
                    if (mips != null) {
                        for (Integer idx : mips) {
                            if (idx != null && idx.intValue() >= 0) {
                                bits.set(idx.intValue());
                            }
                        }
                    }
                }
            }
        }
        this.oalgo$mipmappedTargets = bits;
    }

    public boolean oalgo$shouldAllocateMipmaps(int index) {
        BitSet bits = this.oalgo$mipmappedTargets;
        return bits == null || (index >= 0 && bits.get(index));
    }

    public void oalgo$ensureAltForSet(Set<Integer> indices) {
        if (indices == null || indices.isEmpty()) {
            return;
        }
        BitSet pre = this.oalgo$altPreRequested;
        if (pre == null) {
            pre = new BitSet(32);
            this.oalgo$altPreRequested = pre;
        }
        for (Integer box : indices) {
            if (box == null) {
                continue;
            }
            int idx = box.intValue();
            if (idx < 0) {
                continue;
            }
            pre.set(idx);
            RenderTarget[] arr = this.targets;
            if (arr != null && idx < arr.length) {
                RenderTarget rt = arr[idx];
                if (rt != null) {
                    rt.oalgo$ensureAltAllocated();
                }
            }
        }
    }

    public void oalgo$applyPreAlt(int index, RenderTarget rt) {
        BitSet pre = this.oalgo$altPreRequested;
        if (pre != null && rt != null && index >= 0 && pre.get(index)) {
            rt.oalgo$ensureAltAllocated();
        }
    }
}
""",
    "net/irisshaders/iris/shadows/ShadowRenderTargets.java": """package net.irisshaders.iris.shadows;
import net.irisshaders.iris.shaderpack.loading.ProgramArrayId;
import net.irisshaders.iris.shaderpack.programs.ProgramSet;
import net.irisshaders.iris.shaderpack.programs.ProgramSource;
import net.irisshaders.iris.targets.RenderTarget;

public class ShadowRenderTargets {
    private RenderTarget[] targets;
    private boolean oalgo$shadowAltAllowed;

    public RenderTarget get(int index) { return null; }

    public void oalgo$markAltFromProgramSet(ProgramSet programSet) {
        boolean hasFrag = false;
        if (programSet != null) {
            ProgramSource[] arr = programSet.getComposite(ProgramArrayId.ShadowComposite);
            if (arr != null) {
                for (int i = 0; i < arr.length; i++) {
                    ProgramSource ps = arr[i];
                    if (ps != null && ps.getFragmentSource() != null && ps.getFragmentSource().isPresent()) {
                        hasFrag = true;
                        break;
                    }
                }
            }
        }
        this.oalgo$shadowAltAllowed = hasFrag;
        if (hasFrag && this.targets != null) {
            for (int i = 0; i < this.targets.length; i++) {
                RenderTarget rt = this.targets[i];
                if (rt != null) {
                    rt.oalgo$ensureAltAllocated();
                }
            }
        }
    }

    public void oalgo$applyShadowAlt(RenderTarget rt) {
        if (this.oalgo$shadowAltAllowed && rt != null) {
            rt.oalgo$ensureAltAllocated();
        }
    }
}
""",
    "net/irisshaders/iris/targets/ClearPassCreator.java": """package net.irisshaders.iris.targets;
import net.irisshaders.iris.shadows.ShadowRenderTargets;

public class ClearPassCreator {
    private static int[] oalgo$filterAltRenderTargets(RenderTargets targets, int[] drawBuffers) {
        int count = 0;
        for (int i = 0; i < drawBuffers.length; i++) {
            RenderTarget rt = targets.get(drawBuffers[i]);
            if (rt != null && rt.oalgo$hasAlt()) {
                count++;
            }
        }
        if (count == drawBuffers.length) {
            return drawBuffers;
        }
        if (count == 0) {
            return new int[0];
        }
        int[] out = new int[count];
        int p = 0;
        for (int i = 0; i < drawBuffers.length; i++) {
            int id = drawBuffers[i];
            RenderTarget rt = targets.get(id);
            if (rt != null && rt.oalgo$hasAlt()) {
                out[p++] = id;
            }
        }
        return out;
    }

    private static int[] oalgo$filterAltShadowTargets(ShadowRenderTargets targets, int[] drawBuffers) {
        int count = 0;
        for (int i = 0; i < drawBuffers.length; i++) {
            RenderTarget rt = targets.get(drawBuffers[i]);
            if (rt != null && rt.oalgo$hasAlt()) {
                count++;
            }
        }
        if (count == drawBuffers.length) {
            return drawBuffers;
        }
        if (count == 0) {
            return new int[0];
        }
        int[] out = new int[count];
        int p = 0;
        for (int i = 0; i < drawBuffers.length; i++) {
            int id = drawBuffers[i];
            RenderTarget rt = targets.get(id);
            if (rt != null && rt.oalgo$hasAlt()) {
                out[p++] = id;
            }
        }
        return out;
    }
}
""",
}

PATCHER_JAVA_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;
import java.io.*;
import java.nio.file.*;
import java.util.*;

public final class S70IrisVramPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String MARKER_FIELD = "oalgo$irisVramPatched";
    static final String RT = "net/irisshaders/iris/targets/RenderTarget";
    static final String RTB = "net/irisshaders/iris/targets/RenderTarget$Builder";
    static final String RTS = "net/irisshaders/iris/targets/RenderTargets";
    static final String SRTS = "net/irisshaders/iris/shadows/ShadowRenderTargets";
    static final String RFB = "net/irisshaders/iris/targets/RenderFramebuffer";
    static final String WRTS = "net/irisshaders/iris/targets/WorldRenderTargets";
    static final String CPC = "net/irisshaders/iris/targets/ClearPassCreator";
    static final String IRP = "net/irisshaders/iris/pipeline/IrisRenderingPipeline";
    static final String IRIS = "net/irisshaders/iris/Iris";
    static final String APBR = "net/irisshaders/iris/pbr/loader/AtlasPBRLoader";
    static final String PBRM = "net/irisshaders/iris/pbr/texture/PBRTextureManager";
    static final String PSET = "net/irisshaders/iris/shaderpack/programs/ProgramSet";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("usage: S70IrisVramPatcher <check|patch> <inDir> <stubDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path ioDir = Path.of(args[1]);
        Path stubDir = Path.of(args[2]);

        ClassNode irisCn = readClass(ioDir, IRIS);
        boolean irisPatched = hasField(irisCn, MARKER_FIELD);
        ClassNode apbrCn = readClass(ioDir, APBR);
        ClassNode rtbCn = readClass(ioDir, RTB);
        ClassNode rtCn = readClass(ioDir, RT);
        ClassNode rfbCn = readClass(ioDir, RFB);
        ClassNode rtsCn = readClass(ioDir, RTS);
        ClassNode wrtsCn = readClass(ioDir, WRTS);
        ClassNode srtsCn = readClass(ioDir, SRTS);
        ClassNode cpcCn = readClass(ioDir, CPC);
        ClassNode irpCn = readClass(ioDir, IRP);

        boolean allPatched = irisPatched
                && hasMethod(apbrCn, "oalgo$clearPbrIndexCache", "()V")
                && hasField(rtbCn, "oalgo$mipmapsAllowed")
                && hasMethod(rtCn, "oalgo$ensureAltAllocated", "()V")
                && hasMethod(rtsCn, "oalgo$initMipmapTargets", "(L" + PSET + ";)V")
                && hasMethod(srtsCn, "oalgo$markAltFromProgramSet", "(L" + PSET + ";)V")
                && hasMethod(cpcCn, "oalgo$filterAltRenderTargets", "(L" + RTS + ";[I)[I");

        boolean anyPatched = irisPatched
                || hasMethod(apbrCn, "oalgo$clearPbrIndexCache", "()V")
                || hasField(rtbCn, "oalgo$mipmapsAllowed")
                || hasMethod(rtCn, "oalgo$ensureAltAllocated", "()V")
                || hasMethod(rtsCn, "oalgo$initMipmapTargets", "(L" + PSET + ";)V")
                || hasMethod(srtsCn, "oalgo$markAltFromProgramSet", "(L" + PSET + ";)V")
                || hasMethod(cpcCn, "oalgo$filterAltRenderTargets", "(L" + RTS + ";[I)[I");

        if (allPatched) {
            System.out.println("CHECK_OK: Iris VRAM patch already applied");
            System.exit(RC_OK);
        }
        if (anyPatched) {
            System.err.println("PRECOND_FAIL: partial Iris VRAM patch state detected");
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            System.out.println("CHECK_NEEDS_PATCH: Iris VRAM patch missing");
            System.exit(RC_NEEDS_PATCH);
        }

        ClassNode stubApbr = readClass(stubDir, APBR);
        ClassNode stubRt = readClass(stubDir, RT);
        ClassNode stubRtb = readClass(stubDir, RTB);
        ClassNode stubRts = readClass(stubDir, RTS);
        ClassNode stubSrts = readClass(stubDir, SRTS);
        ClassNode stubCpc = readClass(stubDir, CPC);

        patchIris(irisCn);
        patchAtlasPbrLoader(apbrCn, stubApbr);
        patchRenderTargetBuilder(rtbCn, stubRtb);
        patchRenderTarget(rtCn, stubRt);
        patchRenderFramebuffer(rfbCn);
        patchRenderTargets(rtsCn, stubRts);
        patchWorldRenderTargets(wrtsCn);
        patchShadowRenderTargets(srtsCn, stubSrts);
        patchClearPassCreator(cpcCn, stubCpc);
        patchIrisRenderingPipeline(irpCn);

        Map<String, ClassNode> outMap = new LinkedHashMap<>();
        outMap.put(IRIS, irisCn);
        outMap.put(APBR, apbrCn);
        outMap.put(RTB, rtbCn);
        outMap.put(RT, rtCn);
        outMap.put(RFB, rfbCn);
        outMap.put(RTS, rtsCn);
        outMap.put(WRTS, wrtsCn);
        outMap.put(SRTS, srtsCn);
        outMap.put(CPC, cpcCn);
        outMap.put(IRP, irpCn);

        for (Map.Entry<String, ClassNode> e : outMap.entrySet()) {
            String name = e.getKey();
            ClassNode cn = e.getValue();
            checkUniqueMembers(cn);
            byte[] orig = Files.readAllBytes(ioDir.resolve(name + ".class"));
            ClassReader cr = new ClassReader(orig);
            // HARD INVARIANT: COMPUTE_MAXS ONLY — never COMPUTE_FRAMES or EXPAND_FRAMES
            ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] out = cw.toByteArray();
            verifyBytecode(name, out);
            Path dst = ioDir.resolve(name + ".class");
            Files.createDirectories(dst.getParent());
            Files.write(dst, out);
            System.out.println("PATCHED: " + name + " (" + orig.length + " -> " + out.length + " B)");
        }
        System.exit(RC_OK);
    }

    // 1. Iris.setShadersDisabled(): clear PBRTextureManager + AtlasPBRLoader cache on shaders OFF
    static void patchIris(ClassNode cn) {
        MethodNode m = requireMethod(cn, "setShadersDisabled", "()V");
        AbstractInsnNode ret = findLastReturn(m);
        InsnList ins = new InsnList();
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, PBRM, "INSTANCE", "L" + PBRM + ";"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PBRM, "clear", "()V", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, APBR, "oalgo$clearPbrIndexCache", "()V", false));
        m.instructions.insertBefore(ret, ins);
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                MARKER_FIELD, "Z", null, Integer.valueOf(1)));
    }

    // 2. AtlasPBRLoader: add oalgo$clearPbrIndexCache() and clamp maxLevel <= 2 in load(...)
    static void patchAtlasPbrLoader(ClassNode cn, ClassNode stub) {
        requireField(cn, "oalgo$pbrIndexCache", "[Ljava/lang/Object;");
        requireField(cn, "oalgo$pbrIndexLock", "Ljava/lang/Object;");
        cn.methods.add(cloneMethod(requireMethod(stub, "oalgo$clearPbrIndexCache", "()V")));

        MethodNode load = requireMethod(
                cn,
                "load",
                "(Lnet/minecraft/client/renderer/texture/TextureAtlas;"
                        + "Lnet/minecraft/server/packs/resources/ResourceManager;"
                        + "Lnet/irisshaders/iris/pbr/loader/PBRTextureLoader$PBRTextureConsumer;)V");
        MethodInsnNode getMax = null;
        for (AbstractInsnNode insn : load.instructions) {
            if (insn instanceof MethodInsnNode mi
                    && "net/irisshaders/iris/mixin/texture/TextureAtlasAccessor".equals(mi.owner)
                    && "getMaxLevel".equals(mi.name)
                    && "()I".equals(mi.desc)) {
                getMax = mi;
                break;
            }
        }
        if (getMax == null) {
            throw new IllegalStateException("AtlasPBRLoader.load: getMaxLevel() not found");
        }
        // Stack right after getMaxLevel(): [..., int maxLevel] -> Math.min(maxLevel, 2)
        InsnList clamp = new InsnList();
        clamp.add(new InsnNode(Opcodes.ICONST_2));
        clamp.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        load.instructions.insert(getMax, clamp);
    }

    // 3. RenderTarget$Builder: default oalgo$mipmapsAllowed = true + setter
    static void patchRenderTargetBuilder(ClassNode cn, ClassNode stub) {
        cn.fields.add(new FieldNode(Opcodes.ACC_SYNTHETIC, "oalgo$mipmapsAllowed", "Z", null, null));
        MethodNode ctor = requireMethod(cn, "<init>", "()V");
        AbstractInsnNode ret = findLastReturn(ctor);
        InsnList init = new InsnList();
        init.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.add(new InsnNode(Opcodes.ICONST_1));
        init.add(new FieldInsnNode(Opcodes.PUTFIELD, RTB, "oalgo$mipmapsAllowed", "Z"));
        ctor.instructions.insertBefore(ret, init);
        cn.methods.add(cloneMethod(requireMethod(stub, "oalgo$setMipmapsAllowed", "(Z)L" + RTB + ";")));
    }

    // 4. RenderTarget: mipmapsAllowed + lazy altGpuTexture allocation + null-safe close/mips
    static void patchRenderTarget(ClassNode cn, ClassNode stub) {
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$mipmapsAllowed", "Z", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$altAllocated", "Z", null, null));

        // Copy builder.oalgo$mipmapsAllowed BEFORE resizeGpuTextures(w, h) runs in <init>
        MethodNode ctor = requireMethod(cn, "<init>", "(L" + RTB + ";)V");
        MethodInsnNode resizeCall = null;
        for (AbstractInsnNode insn : ctor.instructions) {
            if (insn instanceof MethodInsnNode mi
                    && RT.equals(mi.owner)
                    && "resizeGpuTextures".equals(mi.name)
                    && "(II)V".equals(mi.desc)) {
                resizeCall = mi;
                break;
            }
        }
        if (resizeCall == null) {
            throw new IllegalStateException("RenderTarget.<init>: resizeGpuTextures call not found");
        }
        // Walk back to `aload_0` starting `this.resizeGpuTextures(this.width, this.height)`
        AbstractInsnNode anchor = resizeCall;
        int seenAload0 = 0;
        while (anchor != null) {
            if (anchor instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
                seenAload0++;
                if (seenAload0 == 3) {
                    break;
                }
            }
            anchor = anchor.getPrevious();
        }
        if (anchor == null) {
            throw new IllegalStateException("RenderTarget.<init>: could not find aload_0 receiver before resizeGpuTextures");
        }
        InsnList copyFlag = new InsnList();
        copyFlag.add(new VarInsnNode(Opcodes.ALOAD, 0));
        copyFlag.add(new VarInsnNode(Opcodes.ALOAD, 1));
        copyFlag.add(new FieldInsnNode(Opcodes.GETFIELD, RTB, "oalgo$mipmapsAllowed", "Z"));
        copyFlag.add(new FieldInsnNode(Opcodes.PUTFIELD, RT, "oalgo$mipmapsAllowed", "Z"));
        ctor.instructions.insertBefore(anchor, copyFlag);

        // Replace methods with javac-compiled exact implementations (valid StackMapTables)
        replaceMethod(cn, requireMethod(stub, "resizeGpuTextures", "(II)V"));
        replaceMethod(cn, requireMethod(stub, "closeGpuTextures", "()V"));
        replaceMethod(cn, requireMethod(stub, "getTextureView", "(ZZ)Lcom/mojang/renderpearl/api/textures/GpuTextureView;"));
        replaceMethod(cn, requireMethod(stub, "generateMipmaps", "(Z)V"));
        cn.methods.add(cloneMethod(requireMethod(stub, "oalgo$hasAlt", "()Z")));
        cn.methods.add(cloneMethod(requireMethod(stub, "oalgo$mipmapsAllowed", "()Z")));
        cn.methods.add(cloneMethod(requireMethod(stub, "oalgo$ensureAltAllocated", "()V")));
    }

    // 5. RenderFramebuffer.addColorAttachment(int, RenderTarget, boolean): ensure alt allocated if isAlt
    static void patchRenderFramebuffer(ClassNode cn) {
        MethodNode m = requireMethod(cn, "addColorAttachment", "(IL" + RT + ";Z)V");
        LabelNode cont = new LabelNode();
        InsnList head = new InsnList();
        head.add(new VarInsnNode(Opcodes.ILOAD, 3));
        head.add(new JumpInsnNode(Opcodes.IFEQ, cont));
        head.add(new VarInsnNode(Opcodes.ALOAD, 2));
        head.add(new JumpInsnNode(Opcodes.IFNULL, cont));
        head.add(new VarInsnNode(Opcodes.ALOAD, 2));
        head.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RT, "oalgo$ensureAltAllocated", "()V", false));
        head.add(cont);
        head.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        m.instructions.insert(head);
    }

    // 6. RenderTargets: add BitSet fields + helpers, wire create(int) to pass mipmap flag + pre-alt
    static void patchRenderTargets(ClassNode cn, ClassNode stub) {
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$mipmappedTargets", "Ljava/util/BitSet;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$altPreRequested", "Ljava/util/BitSet;", null, null));
        cn.methods.add(cloneMethod(requireMethod(stub, "oalgo$initMipmapTargets", "(L" + PSET + ";)V")));
        cn.methods.add(cloneMethod(requireMethod(stub, "oalgo$shouldAllocateMipmaps", "(I)Z")));
        cn.methods.add(cloneMethod(requireMethod(stub, "oalgo$ensureAltForSet", "(Ljava/util/Set;)V")));
        cn.methods.add(cloneMethod(requireMethod(stub, "oalgo$applyPreAlt", "(IL" + RT + ";)V")));

        MethodNode create = requireMethod(cn, "create", "(I)V");
        MethodInsnNode buildCall = null;
        for (AbstractInsnNode insn : create.instructions) {
            if (insn instanceof MethodInsnNode mi
                    && RTB.equals(mi.owner)
                    && "build".equals(mi.name)
                    && ("()L" + RT + ";").equals(mi.desc)) {
                buildCall = mi;
                break;
            }
        }
        if (buildCall == null) {
            throw new IllegalStateException("RenderTargets.create: Builder.build() not found");
        }
        // Stack before build(): [..., Builder] -> builder.oalgo$setMipmapsAllowed(this.oalgo$shouldAllocateMipmaps(index))
        InsnList preBuild = new InsnList();
        preBuild.add(new VarInsnNode(Opcodes.ALOAD, 0));
        preBuild.add(new VarInsnNode(Opcodes.ILOAD, 1));
        preBuild.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RTS, "oalgo$shouldAllocateMipmaps", "(I)Z", false));
        preBuild.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RTB, "oalgo$setMipmapsAllowed", "(Z)L" + RTB + ";", false));
        create.instructions.insertBefore(buildCall, preBuild);

        // Stack right after build(): [RenderTarget[], int index, RenderTarget rt]
        // After aastore: call this.oalgo$applyPreAlt(index, this.targets[index])
        AbstractInsnNode aastore = nextReal(buildCall);
        if (aastore == null || aastore.getOpcode() != Opcodes.AASTORE) {
            throw new IllegalStateException("RenderTargets.create: expected AASTORE after build()");
        }
        InsnList postStore = new InsnList();
        postStore.add(new VarInsnNode(Opcodes.ALOAD, 0));
        postStore.add(new VarInsnNode(Opcodes.ILOAD, 1));
        postStore.add(new VarInsnNode(Opcodes.ALOAD, 0));
        postStore.add(new FieldInsnNode(Opcodes.GETFIELD, RTS, "targets", "[L" + RT + ";"));
        postStore.add(new VarInsnNode(Opcodes.ILOAD, 1));
        postStore.add(new InsnNode(Opcodes.AALOAD));
        postStore.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RTS, "oalgo$applyPreAlt", "(IL" + RT + ";)V", false));
        create.instructions.insert(aastore, postStore);
    }

    // 7. WorldRenderTargets.<init>: pre-mark opaque & translucent flipped sets before ClearPassCreator runs
    static void patchWorldRenderTargets(ClassNode cn) {
        MethodNode ctor = requireMethod(
                cn,
                "<init>",
                "(L" + RTS + ";Ljava/util/function/Supplier;Ljava/util/Set;Ljava/util/Set;)V");
        AbstractInsnNode ret = findLastReturn(ctor);
        InsnList ins = new InsnList();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RTS, "oalgo$ensureAltForSet", "(Ljava/util/Set;)V", false));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RTS, "oalgo$ensureAltForSet", "(Ljava/util/Set;)V", false));
        ctor.instructions.insertBefore(ret, ins);
    }

    // 8. ShadowRenderTargets: pass SamplingSettings.getMipmap() to Builder + shadowcomp fragment alt check
    static void patchShadowRenderTargets(ClassNode cn, ClassNode stub) {
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$shadowAltAllowed", "Z", null, null));
        cn.methods.add(cloneMethod(requireMethod(stub, "oalgo$markAltFromProgramSet", "(L" + PSET + ";)V")));
        cn.methods.add(cloneMethod(requireMethod(stub, "oalgo$applyShadowAlt", "(L" + RT + ";)V")));

        MethodNode create = requireMethod(cn, "create", "(I)V");
        MethodInsnNode buildCall = null;
        for (AbstractInsnNode insn : create.instructions) {
            if (insn instanceof MethodInsnNode mi
                    && RTB.equals(mi.owner)
                    && "build".equals(mi.name)
                    && ("()L" + RT + ";").equals(mi.desc)) {
                buildCall = mi;
                break;
            }
        }
        if (buildCall == null) {
            throw new IllegalStateException("ShadowRenderTargets.create: Builder.build() not found");
        }
        InsnList preBuild = new InsnList();
        preBuild.add(new VarInsnNode(Opcodes.ALOAD, 2));
        preBuild.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                "net/irisshaders/iris/shaderpack/properties/PackShadowDirectives$SamplingSettings",
                "getMipmap",
                "()Z",
                false));
        preBuild.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RTB, "oalgo$setMipmapsAllowed", "(Z)L" + RTB + ";", false));
        create.instructions.insertBefore(buildCall, preBuild);

        AbstractInsnNode aastore = nextReal(buildCall);
        if (aastore == null || aastore.getOpcode() != Opcodes.AASTORE) {
            throw new IllegalStateException("ShadowRenderTargets.create: expected AASTORE after build()");
        }
        InsnList postStore = new InsnList();
        postStore.add(new VarInsnNode(Opcodes.ALOAD, 0));
        postStore.add(new VarInsnNode(Opcodes.ALOAD, 0));
        postStore.add(new FieldInsnNode(Opcodes.GETFIELD, SRTS, "targets", "[L" + RT + ";"));
        postStore.add(new VarInsnNode(Opcodes.ILOAD, 1));
        postStore.add(new InsnNode(Opcodes.AALOAD));
        postStore.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SRTS, "oalgo$applyShadowAlt", "(L" + RT + ";)V", false));
        create.instructions.insert(aastore, postStore);
    }

    // 9. ClearPassCreator: skip alt ClearPass entries for RenderTargets without allocated alt
    static void patchClearPassCreator(ClassNode cn, ClassNode stub) {
        cn.methods.add(cloneMethod(requireMethod(stub, "oalgo$filterAltRenderTargets", "(L" + RTS + ";[I)[I")));
        cn.methods.add(cloneMethod(requireMethod(stub, "oalgo$filterAltShadowTargets", "(L" + SRTS + ";[I)[I")));

        // lambda$createClearPasses$4(int maxDrawBuffers, List out, RenderTargets rt, ClearPassInformation info, IntList ids)
        MethodNode lamC = requireMethod(
                cn,
                "lambda$createClearPasses$4",
                "(ILjava/util/List;L" + RTS + ";Lnet/irisshaders/iris/targets/ClearPassInformation;Lit/unimi/dsi/fastutil/ints/IntList;)V");
        wrapAltClearPass(
                lamC,
                RTS,
                "createClearFramebuffer",
                "(Z[I)L" + RFB + ";",
                "oalgo$filterAltRenderTargets",
                "(L" + RTS + ";[I)[I",
                2, 6, 8, true);

        // lambda$createShadowClearPasses$1(int maxDrawBuffers, List out, ShadowRenderTargets srt, Vector4f col, IntList ids)
        MethodNode lamS = requireMethod(
                cn,
                "lambda$createShadowClearPasses$1",
                "(ILjava/util/List;L" + SRTS + ";Lorg/joml/Vector4f;Lit/unimi/dsi/fastutil/ints/IntList;)V");
        wrapAltClearPass(
                lamS,
                SRTS,
                "createFramebufferWritingToAlt",
                "([I)L" + RFB + ";",
                "oalgo$filterAltShadowTargets",
                "(L" + SRTS + ";[I)[I",
                2, 6, 8, false);
    }

    static void wrapAltClearPass(
            MethodNode m,
            String targetsOwner,
            String createFbMethod,
            String createFbDesc,
            String filterMethod,
            String filterDesc,
            int targetsVar,
            int drawBufVar,
            int altTmpVar,
            boolean isRenderTargets) {
        MethodInsnNode call = null;
        for (AbstractInsnNode insn : m.instructions) {
            if (insn instanceof MethodInsnNode mi
                    && targetsOwner.equals(mi.owner)
                    && createFbMethod.equals(mi.name)
                    && createFbDesc.equals(mi.desc)) {
                if (!isRenderTargets) {
                    call = mi;
                    break;
                }
                // For createClearFramebuffer(boolean, int[]), pick the call preceded by `iconst_1; aload drawBufVar`
                AbstractInsnNode p1 = prevReal(mi);
                AbstractInsnNode p2 = p1 != null ? prevReal(p1) : null;
                if (p2 != null && p2.getOpcode() == Opcodes.ICONST_1) {
                    call = mi;
                    break;
                }
            }
        }
        if (call == null) {
            throw new IllegalStateException(m.name + ": alt clear framebuffer call not found");
        }
        // Find start of `aload_1; new ClearPass; ...` before `call`
        AbstractInsnNode start = call;
        while (start != null) {
            if (start instanceof TypeInsnNode ti
                    && ti.getOpcode() == Opcodes.NEW
                    && "net/irisshaders/iris/targets/ClearPass".equals(ti.desc)) {
                start = prevReal(start);
                break;
            }
            start = start.getPrevious();
        }
        if (start == null || !(start instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1)) {
            throw new IllegalStateException(m.name + ": could not locate `aload_1; new ClearPass`");
        }
        // Find `pop` ending `out.add(new ClearPass(...))` after `call`
        AbstractInsnNode end = call;
        while (end != null) {
            if (end instanceof MethodInsnNode mi
                    && "java/util/List".equals(mi.owner)
                    && "add".equals(mi.name)) {
                end = nextReal(end);
                break;
            }
            end = end.getNext();
        }
        if (end == null || end.getOpcode() != Opcodes.POP) {
            throw new IllegalStateException(m.name + ": could not locate POP after List.add for alt ClearPass");
        }
        // Replace `aload drawBufVar` argument passed to `createFbMethod` with `aload altTmpVar`
        AbstractInsnNode argLoad = prevReal(call);
        if (!(argLoad instanceof VarInsnNode avi && avi.getOpcode() == Opcodes.ALOAD && avi.var == drawBufVar)) {
            throw new IllegalStateException(m.name + ": unexpected drawBuffers local before " + createFbMethod);
        }
        avi.var = altTmpVar;

        // Verify local variable frame at `start`:
        // lamC: (0=int, 1=List, 2=RenderTargets, 3=ClearPassInformation, 4=IntList, 5=int, 6=[I, 7=int)
        // lamS: (0=int, 1=List, 2=ShadowRenderTargets, 3=Vector4f, 4=IntList, 5=int, 6=[I, 7=int)
        // Note: `altTmpVar` (=8) is only live inside the guarded block; after skipAlt it is dead,
        // so F_SAME matches the exact existing 8-slot locals? NO: javac emitted an extra slot check
        // so we emit F_FULL explicitly matching the exact 8 locals before `start` (plus altTmpVar inside? no branch target inside!).
        // Check: we have NO branch target before skipAlt, so ONLY ONE FrameNode at skipAlt!
        // At skipAlt, local 8 ([I) was assigned on the fallthrough path, so chop it via F_CHOP(1)!
        LabelNode skipAlt = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, targetsVar));
        guard.add(new VarInsnNode(Opcodes.ALOAD, drawBufVar));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CPC, filterMethod, filterDesc, false));
        guard.add(new VarInsnNode(Opcodes.ASTORE, altTmpVar));
        guard.add(new VarInsnNode(Opcodes.ALOAD, altTmpVar));
        guard.add(new InsnNode(Opcodes.ARRAYLENGTH));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, skipAlt));
        m.instructions.insertBefore(start, guard);

        InsnList tail = new InsnList();
        tail.add(skipAlt);
        // At `67:` javac emitted chop_frame(1) leaving 7 locals (0..6: int, List, targets, info/color, IntList, int, [I).
        // Slot 8 ([I altTmp) is only live inside the guarded block, so F_FULL with exact 7 locals keeps the following loop chop_frame exact.
        Object[] locals = new Object[] {
            Opcodes.INTEGER,
            "java/util/List",
            targetsOwner,
            isRenderTargets ? "net/irisshaders/iris/targets/ClearPassInformation" : "org/joml/Vector4f",
            "it/unimi/dsi/fastutil/ints/IntList",
            Opcodes.INTEGER,
            "[I"
        };
        tail.add(new FrameNode(Opcodes.F_FULL, locals.length, locals, 0, new Object[0]));
        m.instructions.insert(end, tail);
    }

    // 10. IrisRenderingPipeline.<init>(ProgramSet): initialize mipmap target set + shadowcomp alt flag
    static void patchIrisRenderingPipeline(ClassNode cn) {
        MethodNode ctor = requireMethod(cn, "<init>", "(L" + PSET + ";)V");

        FieldInsnNode putRt = null;
        MethodInsnNode shadowClearCall = null;
        for (AbstractInsnNode insn : ctor.instructions) {
            if (putRt == null
                    && insn instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.PUTFIELD
                    && IRP.equals(fi.owner)
                    && "renderTargets".equals(fi.name)) {
                putRt = fi;
            }
            if (shadowClearCall == null
                    && insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && CPC.equals(mi.owner)
                    && "createShadowClearPasses".equals(mi.name)) {
                shadowClearCall = mi;
            }
        }
        if (putRt == null || shadowClearCall == null) {
            throw new IllegalStateException("IrisRenderingPipeline.<init>: anchors missing putRt=" + putRt + " shadowClear=" + shadowClearCall);
        }
        InsnList initMips = new InsnList();
        initMips.add(new VarInsnNode(Opcodes.ALOAD, 0));
        initMips.add(new FieldInsnNode(Opcodes.GETFIELD, IRP, "renderTargets", "L" + RTS + ";"));
        initMips.add(new VarInsnNode(Opcodes.ALOAD, 1));
        initMips.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RTS, "oalgo$initMipmapTargets", "(L" + PSET + ";)V", false));
        ctor.instructions.insert(putRt, initMips);

        // Insert `this.shadowRenderTargets.oalgo$markAltFromProgramSet(programSet);` right before `aload_0; aload_0; getfield shadowRenderTargets; ...; createShadowClearPasses`
        AbstractInsnNode scStart = shadowClearCall;
        int seenAload0 = 0;
        while (scStart != null) {
            if (scStart instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
                seenAload0++;
                if (seenAload0 == 2) {
                    break;
                }
            }
            scStart = scStart.getPrevious();
        }
        if (scStart == null) {
            throw new IllegalStateException("IrisRenderingPipeline.<init>: could not find start of shadowClearPasses assignment");
        }
        InsnList markShadow = new InsnList();
        markShadow.add(new VarInsnNode(Opcodes.ALOAD, 0));
        markShadow.add(new FieldInsnNode(Opcodes.GETFIELD, IRP, "shadowRenderTargets", "L" + SRTS + ";"));
        markShadow.add(new VarInsnNode(Opcodes.ALOAD, 1));
        markShadow.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SRTS, "oalgo$markAltFromProgramSet", "(L" + PSET + ";)V", false));
        ctor.instructions.insertBefore(scStart, markShadow);
    }

    static ClassNode readClass(Path root, String internalName) throws IOException {
        byte[] raw = Files.readAllBytes(root.resolve(internalName + ".class"));
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        return cn;
    }

    static MethodNode cloneMethod(MethodNode src) {
        MethodNode dst = new MethodNode(src.access, src.name, src.desc, src.signature,
                src.exceptions == null ? null : src.exceptions.toArray(new String[0]));
        src.accept(dst);
        return dst;
    }

    static void replaceMethod(ClassNode cn, MethodNode replacement) {
        boolean removed = cn.methods.removeIf(m -> replacement.name.equals(m.name) && replacement.desc.equals(m.desc));
        if (!removed) {
            throw new IllegalStateException("Target method missing for replacement: " + cn.name + "." + replacement.name + replacement.desc);
        }
        cn.methods.add(cloneMethod(replacement));
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) return true;
        }
        return false;
    }

    static void requireField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name) && desc.equals(f.desc)) return;
        }
        throw new IllegalStateException("Missing field " + cn.name + "." + name + ":" + desc);
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return true;
        }
        return false;
    }

    static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static AbstractInsnNode findLastReturn(MethodNode m) {
        AbstractInsnNode last = null;
        for (AbstractInsnNode insn : m.instructions) {
            if (insn.getOpcode() == Opcodes.RETURN) last = insn;
        }
        if (last == null) throw new IllegalStateException("No RETURN in " + m.name);
        return last;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode insn) {
        AbstractInsnNode p = insn.getPrevious();
        while (p != null && (p.getType() == AbstractInsnNode.LABEL
                || p.getType() == AbstractInsnNode.LINE
                || p.getType() == AbstractInsnNode.FRAME)) {
            p = p.getPrevious();
        }
        return p;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode insn) {
        AbstractInsnNode n = insn.getNext();
        while (n != null && (n.getType() == AbstractInsnNode.LABEL
                || n.getType() == AbstractInsnNode.LINE
                || n.getType() == AbstractInsnNode.FRAME)) {
            n = n.getNext();
        }
        return n;
    }

    static void checkUniqueMembers(ClassNode cn) {
        Set<String> fs = new HashSet<>();
        for (FieldNode f : cn.fields) {
            if (!fs.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field in " + cn.name + ": " + f.name + ":" + f.desc);
            }
        }
        Set<String> ms = new HashSet<>();
        for (MethodNode m : cn.methods) {
            if (!ms.add(m.name + m.desc)) {
                throw new IllegalStateException("Duplicate method in " + cn.name + ": " + m.name + m.desc);
            }
        }
    }

    static void verifyBytecode(String name, byte[] bytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(cn, false), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : cn.methods) {
            try {
                analyzer.analyze(cn.name, m);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + name + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
    }
}
'''


def find_iris_jar(path: pathlib.Path) -> pathlib.Path | None:
    if path.is_file():
        return path
    if path.is_dir():
        hits = sorted(p for p in path.glob("iris*.jar") if p.is_file())
        if len(hits) == 1:
            return hits[0]
        for p in sorted(path.glob("*.jar")):
            try:
                with zipfile.ZipFile(p, "r") as zf:
                    if TARGET_IRIS in zf.namelist():
                        return p
            except zipfile.BadZipFile:
                continue
    return None


def write_deterministic_jar(src_jar: pathlib.Path, dst_jar: pathlib.Path, replacements: dict[str, bytes]) -> str:
    tmp_dst = dst_jar.with_suffix(dst_jar.suffix + ".oalgo_tmp")
    try:
        with zipfile.ZipFile(src_jar, "r") as zin:
            entries = sorted(zin.infolist(), key=lambda i: i.filename)
            with zipfile.ZipFile(tmp_dst, "w") as zout:
                seen: set[str] = set()
                for info in entries:
                    name = info.filename
                    if name in seen:
                        continue
                    seen.add(name)
                    if is_signature_entry(name):
                        continue
                    data = replacements[name] if name in replacements else zin.read(name)
                    ni = zipfile.ZipInfo(name, date_time=ZIP_DT)
                    ni.create_system = 3
                    ni.external_attr = info.external_attr
                    fn_low = name.lower()
                    if name.endswith("/") or (fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar")):
                        ni.compress_type = zipfile.ZIP_STORED
                    else:
                        ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, data)
        with zipfile.ZipFile(tmp_dst, "r") as zchk:
            bad = zchk.testzip()
            if bad is not None:
                raise RuntimeError(f"CORRUPT_ZIP after patch: {bad}")
        os.replace(tmp_dst, dst_jar)
    finally:
        if tmp_dst.exists():
            try:
                tmp_dst.unlink()
            except OSError:
                pass
    return hashlib.sha256(dst_jar.read_bytes()).hexdigest()


def run_patcher(jar_path: pathlib.Path, out_path: pathlib.Path, check_only: bool, asm_dir: str | None) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        missing = [t for t in ALL_TARGETS if t not in names]
        if missing:
            print(f"PRECOND_FAIL: missing Iris classes: {missing}", file=sys.stderr)
            return 2
        extracted = {t: zf.read(t) for t in ALL_TARGETS}

    if check_only:
        has_marker = MARKER_FIELD in extracted[TARGET_IRIS]
        has_all = (
            has_marker
            and b"oalgo$clearPbrIndexCache" in extracted["net/irisshaders/iris/pbr/loader/AtlasPBRLoader.class"]
            and b"oalgo$mipmapsAllowed" in extracted["net/irisshaders/iris/targets/RenderTarget$Builder.class"]
            and b"oalgo$ensureAltAllocated" in extracted["net/irisshaders/iris/targets/RenderTarget.class"]
            and b"oalgo$initMipmapTargets" in extracted["net/irisshaders/iris/targets/RenderTargets.class"]
            and b"oalgo$markAltFromProgramSet" in extracted["net/irisshaders/iris/shadows/ShadowRenderTargets.class"]
            and b"oalgo$filterAltRenderTargets" in extracted["net/irisshaders/iris/targets/ClearPassCreator.class"]
        )
        if has_all:
            print(f"CHECK_OK: {jar_path} already patched (s70 Iris VRAM)")
            return 0
        if has_marker:
            print(f"PRECOND_FAIL: {jar_path} partially patched (s70 Iris VRAM)", file=sys.stderr)
            return 2
        print(f"CHECK_NEEDS_PATCH: {jar_path} missing s70 Iris VRAM patch")
        return 1

    javac = find_java_tool("javac")
    java = find_java_tool("java")
    asm_jars = find_asm_jars(asm_dir)
    asm_cp = os.pathsep.join(str(p) for p in asm_jars)

    with tempfile.TemporaryDirectory(prefix="s70_iris_vram_") as td:
        tdir = pathlib.Path(td)
        io_dir = tdir / "io"
        stub_src_dir = tdir / "stub_src"
        stub_cls_dir = tdir / "stub_cls"
        tool_dir = tdir / "tool"
        for d in (io_dir, stub_src_dir, stub_cls_dir, tool_dir):
            d.mkdir(parents=True, exist_ok=True)

        for rel, data in extracted.items():
            dst = io_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(data)

        stub_files = []
        for rel, src in STUB_SOURCES.items():
            sf = stub_src_dir / rel
            sf.parent.mkdir(parents=True, exist_ok=True)
            sf.write_text(src, encoding="utf-8", newline="\n")
            stub_files.append(str(sf))

        c_stub = subprocess.run(
            [javac, "--release", "25", "-d", str(stub_cls_dir), *stub_files],
            capture_output=True,
        )
        if c_stub.returncode != 0:
            sys.stderr.write(c_stub.stderr.decode("utf-8", errors="replace"))
            return 2

        patcher_src = tool_dir / "S70IrisVramPatcher.java"
        patcher_src.write_text(PATCHER_JAVA_SRC, encoding="utf-8", newline="\n")
        c_tool = subprocess.run(
            [javac, "--release", "25", "-cp", asm_cp, "-d", str(tool_dir), str(patcher_src)],
            capture_output=True,
        )
        if c_tool.returncode != 0:
            sys.stderr.write(c_tool.stderr.decode("utf-8", errors="replace"))
            return 2

        r = subprocess.run(
            [java, "-cp", f"{tool_dir}{os.pathsep}{asm_cp}", "S70IrisVramPatcher", "patch", str(io_dir), str(stub_cls_dir)],
            capture_output=True,
        )
        sys.stdout.write(r.stdout.decode("utf-8", errors="replace"))
        sys.stderr.write(r.stderr.decode("utf-8", errors="replace"))
        if r.returncode != 0:
            return r.returncode

        replacements = {rel: (io_dir / rel).read_bytes() for rel in ALL_TARGETS}
        changed = any(replacements[rel] != extracted[rel] for rel in ALL_TARGETS)
        if not changed:
            if out_path != jar_path:
                out_path.write_bytes(jar_path.read_bytes())
            sha = hashlib.sha256(out_path.read_bytes()).hexdigest()
            print(f"ALREADY_PATCHED -> {out_path} ({out_path.stat().st_size} B, sha256={sha})")
            return 0

        sha = write_deterministic_jar(jar_path, out_path, replacements)
        print(f"PATCHED -> {out_path} ({out_path.stat().st_size} B, sha256={sha})")
        return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", metavar="JAR_OR_DIR", help="Read-only check: 0=patched, 1=missing, 2=error")
    mode.add_argument("--apply", metavar="JAR_OR_DIR", help="Apply patch idempotently")
    ap.add_argument("--output", type=pathlib.Path, help="Optional output JAR path (for --apply)")
    ap.add_argument("--asm-dir", help="Optional directory containing OW2 ASM 9.x JARs")
    args = ap.parse_args()

    target = pathlib.Path(args.check if args.check else args.apply)
    jar_path = find_iris_jar(target)
    if jar_path is None:
        print(f"PRECOND_FAIL: could not locate Iris JAR at {target}", file=sys.stderr)
        return 2

    out_path = args.output if args.output else jar_path
    return run_patcher(jar_path, out_path, bool(args.check), args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
