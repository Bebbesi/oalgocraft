#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Neon XHigh Render/Vulkan Bug Hunt (MC 26.4).

Fixes 10 confirmed client rendering / Vulkan 1.4 / Iris / GUI bugs across 3 target JARs:

1. CustomPlayerModels-26.4-0.6.28c.jar
   - com/tom/cpm/client/Panel3dImpl.takeScreenshot(Vec2i):
     Unconditionally invoked LWJGL GL11.glReadPixels without checking the active
     RenderPearl backend, crashing with IllegalStateException ("There is no OpenGL
     context current in the current thread") under Vulkan 1.4.
     Fix: Guard GL11.glReadPixels behind RenderSystem.getDevice().getDeviceInfo()
     .backendName().contains("OpenGL") and implement Vulkan/RenderPearl pixel readback
     via mc.gameRenderer.mainRenderTarget().getColorTexture() + GpuDevice.createBuffer
     + CommandEncoder.copyTextureToBuffer + GpuFence.awaitCompletion + GpuBuffer.map,
     with safe empty-Image fallback on error.

2. Create-Suite-26.4.jar
   - net/createmod/ponder/api/client/registration/PonderTag.render(GuiGraphicsExtractor, int, int):
     Stray MC 1.21.1 blitOffset=0 shifted args into 11-arg blit(..., color), yielding
     width=0 and color=64 (alpha=0) -> 100% invisible texture Ponder tag icons.
     Fix: Drop stray iconst_0 and invoke 10-arg blit(TEXTURED, loc, 0, 0, 0f, 0f, 64, 64, 64, 64).
   - com/modpack/linktablet/client/EmoteText.drawGui(...):
     Swapped (u, v) and (width, height) in 12-arg GuiGraphicsExtractor.blit, passing
     run.width() as u, lineHeight as v, and 0 as width -> 100% invisible LinkTablet emotes.
     Fix: Pass u=0f, v=(float)(frame * sprite.frameH()), width=run.width(), height=lineHeight.
   - com/simibubi/create/content/trains/station/StationScreen.renderWindow(...):
     Called 9-arg GuiGraphicsExtractor.blit(Identifier, x0, y0, x1, y1, u0, u1, v0, v1)
     with (loc, x, y, u, v, 16f, 16f, texW, texH) -> corrupted/invisible train map sprites.
     Fix: Invoke 10-arg blit(TEXTURED, loc, x, y, (float)u, (float)v, 16, 16, texW, texH).
   - com/mred231/aeroworks/foundation/gui/AeroworksIcons.render(...):
     Same 9-arg blit overload mismatch with (ATLAS, x, y, u, v, 16f, 16f, 256f, 256f).
     Fix: Invoke 10-arg blit(TEXTURED, ATLAS, x, y, (float)u, (float)v, 16, 16, 256, 256).
   - com/modpack/linktablet/client/screen/chrome/NineSlice.tile(...) & NineSlice.piece(...):
     Same 9-arg blit overload mismatch in both methods -> broken/invisible LinkTablet chrome.
     Fix: Invoke 10-arg blit(TEXTURED, Chrome.ATLAS, dx, dy, (float)u, (float)v, w, h, 256, 256).
   - com/tiestoettoet/create_train_parts/content/trains/catenary/ElectricAssembleButton.lambda$static$0(...):
     Same 9-arg blit overload mismatch with (ICON, x, y, 0, 0, 24f, 16f, 24f, 16f).
     Fix: Invoke 10-arg blit(TEXTURED, ICON, x, y, 0f, 0f, 24, 16, 24, 16).
   - com/rae/creatingspace/content/life_support/spacesuit/
     {Copper,Netherite}OxygenBacktankFirstPersonRenderer.onRenderPlayerHand(RenderArmEvent):
     Unchecked casts to AvatarRenderer / PlayerModel (ClassCastException risk with custom
     player renderers) and hardcoded FULL_BRIGHT (15728880) lighting instead of event.getLightCoords().
     Fix: Add instanceof guards before casts and pass event.getLightCoords().

3. iris-neoforge-1.12.5+mc26.4.1.jar
   - net/irisshaders/iris/pipeline/IrisPipelines.getPipeline(...):
     Missing custom world RenderPipeline mappings in oalgo$orFallback caused
     MixinWorldUniforms.iris$checkPipeline to drop draws (iris$skipDraw=true) under shaders for:
       * simplebedrockmodel:pipeline/bedrock_poly_mesh_cutout -> SHADOW_ENTITIES_CUTOUT / getCutout(iris)
       * simplebedrockmodel:pipeline/particle_additive        -> null (shadow) / getTranslucent(iris)
       * simplebedrockmodel:pipeline/particle_emissive        -> null (shadow) / ENTITIES_EYES_TRANS
       * minecraft:pipeline/skyaesthetics_celestial           -> null (shadow) / SKY_TEXTURED
       * minecraft:pipeline/skyaesthetics_celestial_blend     -> null (shadow) / SKY_TEXTURED
       * minecraft:pipeline/skyaesthetics_colored_stars       -> null (shadow) / SKY_BASIC_COLOR
     Fix: Chain javac-compiled oalgo$orFallbackRenderVulkan(...) right after oalgo$orFallback(...)
     so existing patch_iris_custom_shadow_pipelines_26_4.py --check invariants remain intact.

Uses OW2 ASM 9.x with ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS (never COMPUTE_FRAMES),
explicit F_NEW FrameNodes, and verifies every patched class with CheckClassAdapter + BasicVerifier.
Preserves ZIP_STORED compression (nested JiJ JARs), entry order, dates, and attributes.

Usage:
  python port/tools/patch_xhbh_render_vulkan_26_4.py --check <jar_or_mods_dir>... [--asm-dir <path>]
  python port/tools/patch_xhbh_render_vulkan_26_4.py --apply <jar_or_mods_dir>... [--asm-dir <path>]

Exit codes:
  0  patched / already patched
  1  unpatched (--check)
  2  error / missing target / precondition or verification failure
"""
from __future__ import annotations

import argparse
import os
import re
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

CPM_JAR = "CustomPlayerModels-26.4-0.6.28c.jar"
CREATE_SUITE_JAR = "Create-Suite-26.4.jar"
IRIS_JAR = "iris-neoforge-1.12.5+mc26.4.1.jar"
TARGET_JARS = (CPM_JAR, CREATE_SUITE_JAR, IRIS_JAR)

CPM_TARGETS = (
    "com/tom/cpm/client/Panel3dImpl.class",
)

CREATE_SUITE_TARGETS = (
    "net/createmod/ponder/api/client/registration/PonderTag.class",
    "com/modpack/linktablet/client/EmoteText.class",
    "com/simibubi/create/content/trains/station/StationScreen.class",
    "com/mred231/aeroworks/foundation/gui/AeroworksIcons.class",
    "com/modpack/linktablet/client/screen/chrome/NineSlice.class",
    "com/tiestoettoet/create_train_parts/content/trains/catenary/ElectricAssembleButton.class",
    "com/rae/creatingspace/content/life_support/spacesuit/CopperOxygenBacktankFirstPersonRenderer.class",
    "com/rae/creatingspace/content/life_support/spacesuit/NetheriteOxygenBacktankFirstPersonRenderer.class",
)

IRIS_TARGETS = (
    "net/irisshaders/iris/pipeline/IrisPipelines.class",
)

DIGEST_LINE_RE = re.compile(r"^(?:SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:.*", re.IGNORECASE)

# Minimal compile-only stubs for javac helper transplantation (exact opcodes: interface vs class).
STUB_SOURCES: dict[str, str] = {
    # --- CPM Panel3dImpl Vulkan readback stubs ---
    "com/tom/cpl/math/Vec2i.java": r"""
package com.tom.cpl.math;
public class Vec2i {
    public int x;
    public int y;
}
""",
    "com/tom/cpl/util/Image.java": r"""
package com.tom.cpl.util;
public class Image {
    public Image(int w, int h) {}
    public void setRGB(int x, int y, int argb) {}
}
""",
    "com/tom/cpl/gui/IGui.java": r"""
package com.tom.cpl.gui;
public interface IGui {
    Object getNativeGui();
}
""",
    "com/tom/cpm/shared/gui/panel/Panel3d.java": r"""
package com.tom.cpm.shared.gui.panel;
import com.tom.cpl.gui.IGui;
import com.tom.cpl.math.Vec2i;
public class Panel3d {
    public IGui getGui() { return null; }
    public static abstract class Panel3dNative {
        protected Panel3d panel;
        protected Vec2i renderPos;
    }
}
""",
    "com/tom/cpm/client/GuiImpl.java": r"""
package com.tom.cpm.client;
public class GuiImpl {
    public int width;
    public int height;
}
""",
    "com/mojang/blaze3d/platform/Window.java": r"""
package com.mojang.blaze3d.platform;
public class Window {
    public int getWidth() { return 0; }
    public int getHeight() { return 0; }
}
""",
    "com/mojang/renderpearl/api/GpuFormat.java": r"""
package com.mojang.renderpearl.api;
public final class GpuFormat {
    public int blockSize() { return 4; }
}
""",
    "com/mojang/renderpearl/api/textures/GpuTexture.java": r"""
package com.mojang.renderpearl.api.textures;
import com.mojang.renderpearl.api.GpuFormat;
public interface GpuTexture {
    int getWidth(int mipLevel);
    int getHeight(int mipLevel);
    GpuFormat getFormat();
}
""",
    "com/mojang/blaze3d/pipeline/RenderTarget.java": r"""
package com.mojang.blaze3d.pipeline;
import com.mojang.renderpearl.api.textures.GpuTexture;
public abstract class RenderTarget {
    public GpuTexture getColorTexture() { return null; }
}
""",
    "net/minecraft/client/renderer/GameRenderer.java": r"""
package net.minecraft.client.renderer;
import com.mojang.blaze3d.pipeline.RenderTarget;
public class GameRenderer {
    public RenderTarget mainRenderTarget() { return null; }
}
""",
    "net/minecraft/client/Minecraft.java": r"""
package net.minecraft.client;
import com.mojang.blaze3d.platform.Window;
import net.minecraft.client.renderer.GameRenderer;
public class Minecraft {
    public GameRenderer gameRenderer;
    public Window getWindow() { return null; }
}
""",
    "com/mojang/renderpearl/api/device/DeviceInfo.java": r"""
package com.mojang.renderpearl.api.device;
public final class DeviceInfo {
    public String backendName() { return ""; }
}
""",
    "com/mojang/renderpearl/api/buffers/GpuBufferSlice.java": r"""
package com.mojang.renderpearl.api.buffers;
import java.nio.ByteBuffer;
public final class GpuBufferSlice {
    public static final class MappedView implements AutoCloseable {
        public ByteBuffer data() { return null; }
        public void close() {}
    }
}
""",
    "com/mojang/renderpearl/api/buffers/GpuBuffer.java": r"""
package com.mojang.renderpearl.api.buffers;
public interface GpuBuffer {
    GpuBufferSlice.MappedView map(boolean read, boolean write);
    void close();
}
""",
    "com/mojang/renderpearl/api/commands/GpuFence.java": r"""
package com.mojang.renderpearl.api.commands;
public interface GpuFence {
    boolean awaitCompletion(long timeoutNanos);
    void close();
}
""",
    "com/mojang/renderpearl/api/commands/CommandEncoder.java": r"""
package com.mojang.renderpearl.api.commands;
import com.mojang.renderpearl.api.buffers.GpuBuffer;
import com.mojang.renderpearl.api.textures.GpuTexture;
public interface CommandEncoder {
    void copyTextureToBuffer(GpuTexture src, GpuBuffer dst, long offset, int mipLevel, int x, int y, int width, int height);
    GpuFence createFence();
    void submit();
}
""",
    "com/mojang/renderpearl/api/device/GpuDevice.java": r"""
package com.mojang.renderpearl.api.device;
import java.util.function.Supplier;
import com.mojang.renderpearl.api.buffers.GpuBuffer;
import com.mojang.renderpearl.api.commands.CommandEncoder;
public interface GpuDevice {
    DeviceInfo getDeviceInfo();
    GpuBuffer createBuffer(Supplier<String> label, int usage, long size);
    CommandEncoder createCommandEncoder();
}
""",
    "com/mojang/blaze3d/systems/RenderSystem.java": r"""
package com.mojang.blaze3d.systems;
import com.mojang.renderpearl.api.device.GpuDevice;
public class RenderSystem {
    public static GpuDevice getDevice() { return null; }
}
""",
    "com/tom/cpm/client/Panel3dImpl.java": r"""
package com.tom.cpm.client;

import java.nio.ByteBuffer;
import com.mojang.blaze3d.pipeline.RenderTarget;
import com.mojang.blaze3d.systems.RenderSystem;
import com.mojang.renderpearl.api.buffers.GpuBuffer;
import com.mojang.renderpearl.api.buffers.GpuBufferSlice;
import com.mojang.renderpearl.api.commands.CommandEncoder;
import com.mojang.renderpearl.api.commands.GpuFence;
import com.mojang.renderpearl.api.device.DeviceInfo;
import com.mojang.renderpearl.api.device.GpuDevice;
import com.mojang.renderpearl.api.textures.GpuTexture;
import com.tom.cpl.math.Vec2i;
import com.tom.cpl.util.Image;
import com.tom.cpm.shared.gui.panel.Panel3d;
import net.minecraft.client.Minecraft;

public class Panel3dImpl extends Panel3d.Panel3dNative {
    private Minecraft mc;

    private static boolean oalgo$isOpenGlBackend() {
        try {
            GpuDevice device = RenderSystem.getDevice();
            if (device == null) {
                return false;
            }
            DeviceInfo info = device.getDeviceInfo();
            if (info == null) {
                return false;
            }
            String backend = info.backendName();
            return backend != null && backend.contains("OpenGL");
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static String oalgo$screenshotLabel() {
        return "CPM Panel3d screenshot";
    }

    private Image oalgo$takeScreenshotVulkan(Vec2i size) {
        int outW = 1;
        int outH = 1;
        try {
            GuiImpl gui = (GuiImpl) this.panel.getGui().getNativeGui();
            int winW = this.mc.getWindow().getWidth();
            int winH = this.mc.getWindow().getHeight();
            float sx = gui.width > 0 ? ((float) winW / (float) gui.width) : 1.0f;
            float sy = gui.height > 0 ? ((float) winH / (float) gui.height) : 1.0f;
            outW = Math.max(1, (int) (sx * size.x));
            outH = Math.max(1, (int) (sy * size.y));
            Image img = new Image(outW, outH);

            RenderTarget target = this.mc.gameRenderer.mainRenderTarget();
            if (target == null) {
                return img;
            }
            GpuTexture colorTex = target.getColorTexture();
            if (colorTex == null) {
                return img;
            }
            int texW = colorTex.getWidth(0);
            int texH = colorTex.getHeight(0);
            if (texW <= 0 || texH <= 0) {
                return img;
            }

            int rx = (int) (sx * this.renderPos.x);
            int ry = texH - outH - (int) (sy * this.renderPos.y);
            int x0 = Math.max(0, Math.min(rx, texW));
            int y0 = Math.max(0, Math.min(ry, texH));
            int x1 = Math.max(x0, Math.min(rx + outW, texW));
            int y1 = Math.max(y0, Math.min(ry + outH, texH));
            int cw = x1 - x0;
            int ch = y1 - y0;
            if (cw <= 0 || ch <= 0) {
                return img;
            }
            int bpp = colorTex.getFormat().blockSize();
            if (bpp < 4) {
                return img;
            }

            GpuDevice device = RenderSystem.getDevice();
            // 9 == GpuBuffer.USAGE_MAP_READ (1) | GpuBuffer.USAGE_COPY_DST (8)
            GpuBuffer buf = device.createBuffer(
                Panel3dImpl::oalgo$screenshotLabel,
                9,
                (long) cw * (long) ch * (long) bpp
            );
            GpuFence fence = null;
            try {
                CommandEncoder enc = device.createCommandEncoder();
                enc.copyTextureToBuffer(colorTex, buf, 0L, 0, x0, y0, cw, ch);
                fence = enc.createFence();
                enc.submit();
                if (fence.awaitCompletion(5_000_000_000L)) {
                    try (GpuBufferSlice.MappedView view = buf.map(true, false)) {
                        ByteBuffer data = view.data();
                        for (int row = 0; row < ch; row++) {
                            int destY = outH - 1 - (row + (y0 - ry));
                            if (destY < 0 || destY >= outH) {
                                continue;
                            }
                            int rowOff = row * cw;
                            for (int col = 0; col < cw; col++) {
                                int destX = col + (x0 - rx);
                                if (destX < 0 || destX >= outW) {
                                    continue;
                                }
                                int abgr = data.getInt((col + rowOff) * bpp);
                                int r = abgr & 0xFF;
                                int g = (abgr >>> 8) & 0xFF;
                                int b = (abgr >>> 16) & 0xFF;
                                img.setRGB(destX, destY, 0xFF000000 | (r << 16) | (g << 8) | b);
                            }
                        }
                    }
                }
            } finally {
                if (fence != null) {
                    fence.close();
                }
                buf.close();
            }
            return img;
        } catch (Throwable ignored) {
            return new Image(outW, outH);
        }
    }

    public static boolean oalgo$xhbhRenderVulkanPatched() {
        return true;
    }
}
""",
    # --- IrisPipelines fallback extension stubs ---
    "net/minecraft/resources/Identifier.java": r"""
package net.minecraft.resources;
public class Identifier {
    public String getNamespace() { return null; }
    public String getPath() { return null; }
}
""",
    "com/mojang/blaze3d/pipeline/RenderPipeline.java": r"""
package com.mojang.blaze3d.pipeline;
import net.minecraft.resources.Identifier;
public class RenderPipeline {
    public Identifier getLocation() { return null; }
}
""",
    "net/irisshaders/iris/pipeline/IrisRenderingPipeline.java": r"""
package net.irisshaders.iris.pipeline;
public class IrisRenderingPipeline {}
""",
    "net/irisshaders/iris/pipeline/programs/ShaderKey.java": r"""
package net.irisshaders.iris.pipeline.programs;
public final class ShaderKey {
    public static final ShaderKey SKY_BASIC_COLOR = null;
    public static final ShaderKey SKY_TEXTURED = null;
    public static final ShaderKey ENTITIES_EYES_TRANS = null;
    public static final ShaderKey SHADOW_ENTITIES_CUTOUT = null;
}
""",
    "net/irisshaders/iris/pipeline/IrisPipelines.java": r"""
package net.irisshaders.iris.pipeline;

import com.mojang.blaze3d.pipeline.RenderPipeline;
import net.irisshaders.iris.pipeline.programs.ShaderKey;
import net.minecraft.resources.Identifier;

public class IrisPipelines {
    private static ShaderKey getCutout(Object o) { return null; }
    private static ShaderKey getTranslucent(Object o) { return null; }

    private static ShaderKey oalgo$orFallbackRenderVulkan(
            ShaderKey existing,
            IrisRenderingPipeline iris,
            RenderPipeline pipeline,
            boolean shadow) {
        if (existing != null || pipeline == null) {
            return existing;
        }
        Identifier loc = pipeline.getLocation();
        if (loc == null) {
            return null;
        }
        String ns = loc.getNamespace();
        String rawPath = loc.getPath();
        if (ns == null || rawPath == null) {
            return null;
        }
        String path = rawPath;
        int slash = rawPath.lastIndexOf('/');
        if (slash > 0 && slash + 1 < rawPath.length()) {
            boolean allDigits = true;
            for (int i = slash + 1; i < rawPath.length(); i++) {
                char c = rawPath.charAt(i);
                if (c < '0' || c > '9') {
                    allDigits = false;
                    break;
                }
            }
            if (allDigits) {
                path = rawPath.substring(0, slash);
            }
        }

        if (ns.equals("simplebedrockmodel")) {
            if (path.equals("pipeline/bedrock_poly_mesh_cutout")) {
                return shadow ? ShaderKey.SHADOW_ENTITIES_CUTOUT : getCutout(iris);
            }
            if (path.equals("pipeline/particle_additive")) {
                return shadow ? null : getTranslucent(iris);
            }
            if (path.equals("pipeline/particle_emissive")) {
                return shadow ? null : ShaderKey.ENTITIES_EYES_TRANS;
            }
            return null;
        }

        if (ns.equals("minecraft")) {
            if (path.equals("pipeline/skyaesthetics_celestial")
                    || path.equals("pipeline/skyaesthetics_celestial_blend")) {
                return shadow ? null : ShaderKey.SKY_TEXTURED;
            }
            if (path.equals("pipeline/skyaesthetics_colored_stars")) {
                return shadow ? null : ShaderKey.SKY_BASIC_COLOR;
            }
            return null;
        }

        return null;
    }

    public static boolean oalgo$xhbhRenderVulkanPatched() {
        return true;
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

public final class PatchXhbhRenderVulkan {
    private static final String GGE = "net/minecraft/client/gui/GuiGraphicsExtractor";
    private static final String GUI_PIPELINE = "net/minecraft/client/gui/GuiPipeline";
    private static final String GUI_PIPELINE_DESC = "Lnet/minecraft/client/gui/GuiPipeline;";
    private static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    private static final String BLIT_9_DESC = "(L" + IDENTIFIER + ";IIIIFFFF)V";
    private static final String BLIT_10_DESC = "(" + GUI_PIPELINE_DESC + "L" + IDENTIFIER + ";IIFFIIII)V";
    private static final String BLIT_11_DESC = "(" + GUI_PIPELINE_DESC + "L" + IDENTIFIER + ";IIFFIIIII)V";
    private static final String BLIT_12_DESC = "(" + GUI_PIPELINE_DESC + "L" + IDENTIFIER + ";IIFFIIIIII)V";

    private static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        verifyClass(bytes);
        return bytes;
    }

    private static void verifyClass(byte[] bytes) throws Exception {
        ClassNode chk = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(chk, true), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : chk.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(chk.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException(
                    "BasicVerifier failed on " + chk.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("PRECONDITION_MISMATCH: missing " + cn.name + "." + name + desc);
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return true;
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    private static void transplantMethod(ClassNode dst, ClassNode stub, String name, String desc) {
        MethodNode src = requireMethod(stub, name, desc);
        dst.methods.removeIf(m -> m.name.equals(name) && m.desc.equals(desc));
        MethodNode copy = new MethodNode(
            src.access, src.name, src.desc, src.signature,
            src.exceptions == null ? null : src.exceptions.toArray(new String[0])
        );
        src.accept(copy);
        dst.methods.add(copy);
    }

    private static List<AbstractInsnNode> realInsns(MethodNode mn) {
        List<AbstractInsnNode> list = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode) continue;
            list.add(n);
        }
        return list;
    }

    private static boolean isCall(AbstractInsnNode n, int op, String owner, String name, String desc) {
        return n instanceof MethodInsnNode mi
            && mi.getOpcode() == op
            && mi.owner.equals(owner)
            && mi.name.equals(name)
            && mi.desc.equals(desc);
    }

    private static boolean isField(AbstractInsnNode n, int op, String owner, String name, String desc) {
        return n instanceof FieldInsnNode fi
            && fi.getOpcode() == op
            && fi.owner.equals(owner)
            && fi.name.equals(name)
            && fi.desc.equals(desc);
    }

    private static boolean isVar(AbstractInsnNode n, int op, int var) {
        return n instanceof VarInsnNode vi && vi.getOpcode() == op && vi.var == var;
    }

    private static boolean isIntPush(AbstractInsnNode n, int val) {
        if (val == -1) return n.getOpcode() == Opcodes.ICONST_M1;
        if (val >= 0 && val <= 5) return n.getOpcode() == (Opcodes.ICONST_0 + val);
        if (n instanceof IntInsnNode ii && (ii.getOpcode() == Opcodes.BIPUSH || ii.getOpcode() == Opcodes.SIPUSH)) {
            return ii.operand == val;
        }
        if (n instanceof LdcInsnNode li && li.cst instanceof Integer iv) return iv == val;
        return false;
    }

    private static boolean isFloatPush(AbstractInsnNode n, float val) {
        if (val == 0.0f && n.getOpcode() == Opcodes.FCONST_0) return true;
        if (val == 1.0f && n.getOpcode() == Opcodes.FCONST_1) return true;
        if (val == 2.0f && n.getOpcode() == Opcodes.FCONST_2) return true;
        return n instanceof LdcInsnNode li && li.cst instanceof Float fv && Float.compare(fv, val) == 0;
    }

    // -------------------------------------------------------------------------
    // 1. CustomPlayerModels: Panel3dImpl.takeScreenshot Vulkan readback
    // -------------------------------------------------------------------------
    private static boolean patchCpmPanel3dImpl(Path inFile, Path stubFile, Path outFile, boolean apply) throws Exception {
        byte[] orig = Files.readAllBytes(inFile);
        ClassNode cn = new ClassNode();
        new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);

        String owner = "com/tom/cpm/client/Panel3dImpl";
        String takeDesc = "(Lcom/tom/cpl/math/Vec2i;)Lcom/tom/cpl/util/Image;";
        MethodNode mn = requireMethod(cn, "takeScreenshot", takeDesc);

        boolean hasMarker = hasMethod(cn, "oalgo$xhbhRenderVulkanPatched", "()Z");
        boolean hasGuard = false;
        boolean hasGlReadPixels = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isCall(n, Opcodes.INVOKESTATIC, owner, "oalgo$isOpenGlBackend", "()Z")) {
                hasGuard = true;
            }
            if (isCall(n, Opcodes.INVOKESTATIC, "org/lwjgl/opengl/GL11", "glReadPixels", "(IIIIIILjava/nio/FloatBuffer;)V")) {
                hasGlReadPixels = true;
            }
        }
        if (hasMarker && hasGuard) {
            verifyClass(orig);
            return false;
        }
        if (!hasGlReadPixels) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: Panel3dImpl.takeScreenshot missing GL11.glReadPixels");
        }
        if (!apply) return true;

        ClassNode stub = new ClassNode();
        new ClassReader(Files.readAllBytes(stubFile)).accept(stub, ClassReader.EXPAND_FRAMES);
        transplantMethod(cn, stub, "oalgo$isOpenGlBackend", "()Z");
        transplantMethod(cn, stub, "oalgo$screenshotLabel", "()Ljava/lang/String;");
        transplantMethod(cn, stub, "oalgo$takeScreenshotVulkan", takeDesc);
        transplantMethod(cn, stub, "oalgo$xhbhRenderVulkanPatched", "()Z");

        InsnList prefix = new InsnList();
        LabelNode lOpenGl = new LabelNode();
        prefix.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$isOpenGlBackend", "()Z", false));
        prefix.add(new JumpInsnNode(Opcodes.IFNE, lOpenGl));
        prefix.add(new VarInsnNode(Opcodes.ALOAD, 0));
        prefix.add(new VarInsnNode(Opcodes.ALOAD, 1));
        prefix.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "oalgo$takeScreenshotVulkan", takeDesc, false));
        prefix.add(new InsnNode(Opcodes.ARETURN));
        prefix.add(lOpenGl);
        prefix.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{owner, "com/tom/cpl/math/Vec2i"}, 0, new Object[]{}));

        mn.instructions.insert(prefix);
        Files.write(outFile, writeAndVerify(cn));
        return true;
    }

    // -------------------------------------------------------------------------
    // 2a. Create-Suite: PonderTag.render stray iconst_0 -> width=0 / color=64
    // -------------------------------------------------------------------------
    private static boolean patchPonderTag(Path inFile, Path outFile, boolean apply) throws Exception {
        byte[] orig = Files.readAllBytes(inFile);
        ClassNode cn = new ClassNode();
        new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode mn = requireMethod(cn, "render", "(L" + GGE + ";II)V");
        List<AbstractInsnNode> r = realInsns(mn);

        // Already patched check: 10-arg blit preceded by fconst_0, fconst_0, bipush 64 x4
        for (int i = 5; i < r.size(); i++) {
            if (isCall(r.get(i), Opcodes.INVOKEVIRTUAL, GGE, "blit", BLIT_10_DESC)
                    && isIntPush(r.get(i - 1), 64)
                    && isIntPush(r.get(i - 2), 64)
                    && isIntPush(r.get(i - 3), 64)
                    && isIntPush(r.get(i - 4), 64)
                    && isFloatPush(r.get(i - 5), 0.0f)) {
                verifyClass(orig);
                return false;
            }
        }

        // Unpatched pattern: iconst_0, bipush 64 x4, invokevirtual blit 11-arg
        int match = -1;
        for (int i = 6; i < r.size(); i++) {
            if (isCall(r.get(i), Opcodes.INVOKEVIRTUAL, GGE, "blit", BLIT_11_DESC)
                    && isIntPush(r.get(i - 1), 64)
                    && isIntPush(r.get(i - 2), 64)
                    && isIntPush(r.get(i - 3), 64)
                    && isIntPush(r.get(i - 4), 64)
                    && isIntPush(r.get(i - 5), 0)
                    && isFloatPush(r.get(i - 6), 0.0f)) {
                if (match != -1) throw new IllegalStateException("PRECONDITION_MISMATCH: multiple PonderTag blit sites");
                match = i;
            }
        }
        if (match == -1) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: PonderTag.render broken blit pattern not found");
        }
        if (!apply) return true;

        mn.instructions.remove(r.get(match - 5)); // remove stray iconst_0 (blitOffset)
        ((MethodInsnNode) r.get(match)).desc = BLIT_10_DESC;
        Files.write(outFile, writeAndVerify(cn));
        return true;
    }

    // -------------------------------------------------------------------------
    // 2b. Create-Suite: EmoteText.drawGui swapped (u, v) and (width, height)
    // -------------------------------------------------------------------------
    private static boolean patchEmoteText(Path inFile, Path outFile, boolean apply) throws Exception {
        byte[] orig = Files.readAllBytes(inFile);
        ClassNode cn = new ClassNode();
        new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode mn = requireMethod(
            cn, "drawGui",
            "(L" + GGE + ";Lnet/minecraft/client/gui/Font;Lcom/modpack/linktablet/client/EmoteText$Line;IIIIZ)V"
        );
        List<AbstractInsnNode> r = realInsns(mn);
        String runOwner = "com/modpack/linktablet/client/EmoteText$Run";
        String spriteOwner = "com/modpack/linktablet/client/EmoteTextures$Sprite";

        // Already patched pattern: fconst_0, iload 12, aload 11, frameH, imul, i2f, aload 9, width, iload 5
        for (int i = 0; i + 8 < r.size(); i++) {
            if (isFloatPush(r.get(i), 0.0f)
                    && isVar(r.get(i + 1), Opcodes.ILOAD, 12)
                    && isVar(r.get(i + 2), Opcodes.ALOAD, 11)
                    && isCall(r.get(i + 3), Opcodes.INVOKEVIRTUAL, spriteOwner, "frameH", "()I")
                    && r.get(i + 4).getOpcode() == Opcodes.IMUL
                    && r.get(i + 5).getOpcode() == Opcodes.I2F
                    && isVar(r.get(i + 6), Opcodes.ALOAD, 9)
                    && isCall(r.get(i + 7), Opcodes.INVOKEVIRTUAL, runOwner, "width", "()I")
                    && isVar(r.get(i + 8), Opcodes.ILOAD, 5)) {
                verifyClass(orig);
                return false;
            }
        }

        // Unpatched pattern (10 insns):
        //   0: aload 9, 1: Run.width()I, 2: i2f, 3: iload 5, 4: i2f,
        //   5: iconst_0, 6: iload 12, 7: aload 11, 8: Sprite.frameH()I, 9: imul
        int match = -1;
        for (int i = 0; i + 9 < r.size(); i++) {
            if (isVar(r.get(i), Opcodes.ALOAD, 9)
                    && isCall(r.get(i + 1), Opcodes.INVOKEVIRTUAL, runOwner, "width", "()I")
                    && r.get(i + 2).getOpcode() == Opcodes.I2F
                    && isVar(r.get(i + 3), Opcodes.ILOAD, 5)
                    && r.get(i + 4).getOpcode() == Opcodes.I2F
                    && isIntPush(r.get(i + 5), 0)
                    && isVar(r.get(i + 6), Opcodes.ILOAD, 12)
                    && isVar(r.get(i + 7), Opcodes.ALOAD, 11)
                    && isCall(r.get(i + 8), Opcodes.INVOKEVIRTUAL, spriteOwner, "frameH", "()I")
                    && r.get(i + 9).getOpcode() == Opcodes.IMUL) {
                if (match != -1) throw new IllegalStateException("PRECONDITION_MISMATCH: multiple EmoteText blit sites");
                match = i;
            }
        }
        if (match == -1) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: EmoteText.drawGui swapped blit args not found");
        }
        if (!apply) return true;

        InsnList repl = new InsnList();
        repl.add(new InsnNode(Opcodes.FCONST_0));
        repl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 11));
        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, spriteOwner, "frameH", "()I", false));
        repl.add(new InsnNode(Opcodes.IMUL));
        repl.add(new InsnNode(Opcodes.I2F));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 9));
        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, runOwner, "width", "()I", false));
        repl.add(new VarInsnNode(Opcodes.ILOAD, 5));

        mn.instructions.insertBefore(r.get(match), repl);
        for (int k = 0; k < 10; k++) {
            mn.instructions.remove(r.get(match + k));
        }
        Files.write(outFile, writeAndVerify(cn));
        return true;
    }

    // -------------------------------------------------------------------------
    // 2c. Create-Suite: StationScreen.renderWindow 9-arg blit overload bug
    // -------------------------------------------------------------------------
    private static boolean patchStationScreen(Path inFile, Path outFile, boolean apply) throws Exception {
        byte[] orig = Files.readAllBytes(inFile);
        ClassNode cn = new ClassNode();
        new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode mn = requireMethod(cn, "renderWindow", "(L" + GGE + ";IIF)V");
        List<AbstractInsnNode> r = realInsns(mn);
        String agt = "com/simibubi/create/foundation/gui/AllGuiTextures";

        // Already patched check: 10-arg blit preceded by AllGuiTextures.getWidth(), AllGuiTextures.getHeight()
        for (int i = 4; i < r.size(); i++) {
            if (isCall(r.get(i), Opcodes.INVOKEVIRTUAL, GGE, "blit", BLIT_10_DESC)
                    && isCall(r.get(i - 1), Opcodes.INVOKEVIRTUAL, agt, "getHeight", "()I")
                    && isCall(r.get(i - 3), Opcodes.INVOKEVIRTUAL, agt, "getWidth", "()I")) {
                verifyClass(orig);
                return false;
            }
        }

        // Unpatched pattern (16 insns):
        //   0: aload 1, 1: aload 14, 2: getfield AllGuiTextures.location,
        //   3: iload 22, 4: iload 23, 5: iload 24, 6: iload 25,
        //   7: ldc 16.0f, 8: ldc 16.0f,
        //   9: aload 14, 10: getWidth()I, 11: i2f,
        //   12: aload 14, 13: getHeight()I, 14: i2f,
        //   15: invokevirtual blit(Identifier, IIIIFFFF)V
        int match = -1;
        for (int i = 0; i + 15 < r.size(); i++) {
            if (isVar(r.get(i), Opcodes.ALOAD, 1)
                    && isVar(r.get(i + 1), Opcodes.ALOAD, 14)
                    && isField(r.get(i + 2), Opcodes.GETFIELD, agt, "location", "L" + IDENTIFIER + ";")
                    && isVar(r.get(i + 3), Opcodes.ILOAD, 22)
                    && isVar(r.get(i + 4), Opcodes.ILOAD, 23)
                    && isVar(r.get(i + 5), Opcodes.ILOAD, 24)
                    && isVar(r.get(i + 6), Opcodes.ILOAD, 25)
                    && isFloatPush(r.get(i + 7), 16.0f)
                    && isFloatPush(r.get(i + 8), 16.0f)
                    && isVar(r.get(i + 9), Opcodes.ALOAD, 14)
                    && isCall(r.get(i + 10), Opcodes.INVOKEVIRTUAL, agt, "getWidth", "()I")
                    && r.get(i + 11).getOpcode() == Opcodes.I2F
                    && isVar(r.get(i + 12), Opcodes.ALOAD, 14)
                    && isCall(r.get(i + 13), Opcodes.INVOKEVIRTUAL, agt, "getHeight", "()I")
                    && r.get(i + 14).getOpcode() == Opcodes.I2F
                    && isCall(r.get(i + 15), Opcodes.INVOKEVIRTUAL, GGE, "blit", BLIT_9_DESC)) {
                if (match != -1) throw new IllegalStateException("PRECONDITION_MISMATCH: multiple StationScreen blit sites");
                match = i;
            }
        }
        if (match == -1) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: StationScreen.renderWindow 9-arg blit not found");
        }
        if (!apply) return true;

        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        repl.add(new FieldInsnNode(Opcodes.GETSTATIC, GUI_PIPELINE, "TEXTURED", GUI_PIPELINE_DESC));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 14));
        repl.add(new FieldInsnNode(Opcodes.GETFIELD, agt, "location", "L" + IDENTIFIER + ";"));
        repl.add(new VarInsnNode(Opcodes.ILOAD, 22));
        repl.add(new VarInsnNode(Opcodes.ILOAD, 23));
        repl.add(new VarInsnNode(Opcodes.ILOAD, 24));
        repl.add(new InsnNode(Opcodes.I2F));
        repl.add(new VarInsnNode(Opcodes.ILOAD, 25));
        repl.add(new InsnNode(Opcodes.I2F));
        repl.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        repl.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 14));
        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, agt, "getWidth", "()I", false));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 14));
        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, agt, "getHeight", "()I", false));
        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GGE, "blit", BLIT_10_DESC, false));

        mn.instructions.insertBefore(r.get(match), repl);
        for (int k = 0; k < 16; k++) {
            mn.instructions.remove(r.get(match + k));
        }
        Files.write(outFile, writeAndVerify(cn));
        return true;
    }

    // -------------------------------------------------------------------------
    // 2d. Create-Suite: AeroworksIcons.render 9-arg blit overload bug
    // -------------------------------------------------------------------------
    private static boolean patchAeroworksIcons(Path inFile, Path outFile, boolean apply) throws Exception {
        byte[] orig = Files.readAllBytes(inFile);
        ClassNode cn = new ClassNode();
        new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);

        String owner = "com/mred231/aeroworks/foundation/gui/AeroworksIcons";
        MethodNode mn = requireMethod(cn, "render", "(L" + GGE + ";II)V");
        List<AbstractInsnNode> r = realInsns(mn);

        for (AbstractInsnNode n : r) {
            if (isCall(n, Opcodes.INVOKEVIRTUAL, GGE, "blit", BLIT_10_DESC)) {
                verifyClass(orig);
                return false;
            }
        }

        // Unpatched (13 insns):
        //   0: aload 1, 1: getstatic ATLAS, 2: iload 2, 3: iload 3,
        //   4: aload 0, 5: getfield u, 6: aload 0, 7: getfield v,
        //   8: ldc 16.0f, 9: ldc 16.0f, 10: ldc 256.0f, 11: ldc 256.0f,
        //   12: invokevirtual blit(Identifier, IIIIFFFF)V
        if (r.size() < 13
                || !isVar(r.get(0), Opcodes.ALOAD, 1)
                || !isField(r.get(1), Opcodes.GETSTATIC, owner, "ATLAS", "L" + IDENTIFIER + ";")
                || !isVar(r.get(2), Opcodes.ILOAD, 2)
                || !isVar(r.get(3), Opcodes.ILOAD, 3)
                || !isVar(r.get(4), Opcodes.ALOAD, 0)
                || !isField(r.get(5), Opcodes.GETFIELD, owner, "u", "I")
                || !isVar(r.get(6), Opcodes.ALOAD, 0)
                || !isField(r.get(7), Opcodes.GETFIELD, owner, "v", "I")
                || !isFloatPush(r.get(8), 16.0f)
                || !isFloatPush(r.get(9), 16.0f)
                || !isFloatPush(r.get(10), 256.0f)
                || !isFloatPush(r.get(11), 256.0f)
                || !isCall(r.get(12), Opcodes.INVOKEVIRTUAL, GGE, "blit", BLIT_9_DESC)) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: AeroworksIcons.render 9-arg blit not found");
        }
        if (!apply) return true;

        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        repl.add(new FieldInsnNode(Opcodes.GETSTATIC, GUI_PIPELINE, "TEXTURED", GUI_PIPELINE_DESC));
        repl.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "ATLAS", "L" + IDENTIFIER + ";"));
        repl.add(new VarInsnNode(Opcodes.ILOAD, 2));
        repl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        repl.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "u", "I"));
        repl.add(new InsnNode(Opcodes.I2F));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        repl.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "v", "I"));
        repl.add(new InsnNode(Opcodes.I2F));
        repl.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        repl.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        repl.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        repl.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GGE, "blit", BLIT_10_DESC, false));

        mn.instructions.insertBefore(r.get(0), repl);
        for (int k = 0; k < 13; k++) {
            mn.instructions.remove(r.get(k));
        }
        Files.write(outFile, writeAndVerify(cn));
        return true;
    }

    // -------------------------------------------------------------------------
    // 2e. Create-Suite: NineSlice.tile & NineSlice.piece 9-arg blit overload bug
    // -------------------------------------------------------------------------
    private static boolean patchNineSlice(Path inFile, Path outFile, boolean apply) throws Exception {
        byte[] orig = Files.readAllBytes(inFile);
        ClassNode cn = new ClassNode();
        new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);

        String chrome = "com/modpack/linktablet/client/screen/chrome/Chrome";
        MethodNode tileMn = requireMethod(cn, "tile", "(L" + GGE + ";IIIIIIII)V");
        MethodNode pieceMn = requireMethod(cn, "piece", "(L" + GGE + ";IIIIII)V");

        List<AbstractInsnNode> rt = realInsns(tileMn);
        List<AbstractInsnNode> rp = realInsns(pieceMn);

        boolean tileDone = rt.stream().anyMatch(n -> isCall(n, Opcodes.INVOKEVIRTUAL, GGE, "blit", BLIT_10_DESC));
        boolean pieceDone = rp.stream().anyMatch(n -> isCall(n, Opcodes.INVOKEVIRTUAL, GGE, "blit", BLIT_10_DESC));
        if (tileDone && pieceDone) {
            verifyClass(orig);
            return false;
        }

        // tile unpatched (17 insns):
        //   0: aload 0, 1: getstatic Chrome.ATLAS,
        //   2: iload 5, 3: iload 11, 4: iadd,
        //   5: iload 6, 6: iload 9, 7: iadd,
        //   8: iload 1, 9: iload 2,
        //   10: iload 12, 11: i2f, 12: iload 10, 13: i2f,
        //   14: ldc 256.0f, 15: ldc 256.0f,
        //   16: invokevirtual blit(Identifier, IIIIFFFF)V
        int tileMatch = -1;
        if (!tileDone) {
            for (int i = 0; i + 16 < rt.size(); i++) {
                if (isVar(rt.get(i), Opcodes.ALOAD, 0)
                        && isField(rt.get(i + 1), Opcodes.GETSTATIC, chrome, "ATLAS", "L" + IDENTIFIER + ";")
                        && isVar(rt.get(i + 2), Opcodes.ILOAD, 5)
                        && isVar(rt.get(i + 3), Opcodes.ILOAD, 11)
                        && rt.get(i + 4).getOpcode() == Opcodes.IADD
                        && isVar(rt.get(i + 5), Opcodes.ILOAD, 6)
                        && isVar(rt.get(i + 6), Opcodes.ILOAD, 9)
                        && rt.get(i + 7).getOpcode() == Opcodes.IADD
                        && isVar(rt.get(i + 8), Opcodes.ILOAD, 1)
                        && isVar(rt.get(i + 9), Opcodes.ILOAD, 2)
                        && isVar(rt.get(i + 10), Opcodes.ILOAD, 12)
                        && rt.get(i + 11).getOpcode() == Opcodes.I2F
                        && isVar(rt.get(i + 12), Opcodes.ILOAD, 10)
                        && rt.get(i + 13).getOpcode() == Opcodes.I2F
                        && isFloatPush(rt.get(i + 14), 256.0f)
                        && isFloatPush(rt.get(i + 15), 256.0f)
                        && isCall(rt.get(i + 16), Opcodes.INVOKEVIRTUAL, GGE, "blit", BLIT_9_DESC)) {
                    tileMatch = i;
                    break;
                }
            }
            if (tileMatch == -1) {
                throw new IllegalStateException("PRECONDITION_MISMATCH: NineSlice.tile 9-arg blit not found");
            }
        }

        // piece unpatched (13 insns):
        //   0: aload 0, 1: getstatic Chrome.ATLAS,
        //   2: iload 5, 3: iload 6, 4: iload 1, 5: iload 2,
        //   6: iload 3, 7: i2f, 8: iload 4, 9: i2f,
        //   10: ldc 256.0f, 11: ldc 256.0f,
        //   12: invokevirtual blit(Identifier, IIIIFFFF)V
        int pieceMatch = -1;
        if (!pieceDone) {
            for (int i = 0; i + 12 < rp.size(); i++) {
                if (isVar(rp.get(i), Opcodes.ALOAD, 0)
                        && isField(rp.get(i + 1), Opcodes.GETSTATIC, chrome, "ATLAS", "L" + IDENTIFIER + ";")
                        && isVar(rp.get(i + 2), Opcodes.ILOAD, 5)
                        && isVar(rp.get(i + 3), Opcodes.ILOAD, 6)
                        && isVar(rp.get(i + 4), Opcodes.ILOAD, 1)
                        && isVar(rp.get(i + 5), Opcodes.ILOAD, 2)
                        && isVar(rp.get(i + 6), Opcodes.ILOAD, 3)
                        && rp.get(i + 7).getOpcode() == Opcodes.I2F
                        && isVar(rp.get(i + 8), Opcodes.ILOAD, 4)
                        && rp.get(i + 9).getOpcode() == Opcodes.I2F
                        && isFloatPush(rp.get(i + 10), 256.0f)
                        && isFloatPush(rp.get(i + 11), 256.0f)
                        && isCall(rp.get(i + 12), Opcodes.INVOKEVIRTUAL, GGE, "blit", BLIT_9_DESC)) {
                    pieceMatch = i;
                    break;
                }
            }
            if (pieceMatch == -1) {
                throw new IllegalStateException("PRECONDITION_MISMATCH: NineSlice.piece 9-arg blit not found");
            }
        }
        if (!apply) return true;

        if (tileMatch != -1) {
            InsnList repl = new InsnList();
            repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            repl.add(new FieldInsnNode(Opcodes.GETSTATIC, GUI_PIPELINE, "TEXTURED", GUI_PIPELINE_DESC));
            repl.add(new FieldInsnNode(Opcodes.GETSTATIC, chrome, "ATLAS", "L" + IDENTIFIER + ";"));
            repl.add(new VarInsnNode(Opcodes.ILOAD, 5));
            repl.add(new VarInsnNode(Opcodes.ILOAD, 11));
            repl.add(new InsnNode(Opcodes.IADD));
            repl.add(new VarInsnNode(Opcodes.ILOAD, 6));
            repl.add(new VarInsnNode(Opcodes.ILOAD, 9));
            repl.add(new InsnNode(Opcodes.IADD));
            repl.add(new VarInsnNode(Opcodes.ILOAD, 1));
            repl.add(new InsnNode(Opcodes.I2F));
            repl.add(new VarInsnNode(Opcodes.ILOAD, 2));
            repl.add(new InsnNode(Opcodes.I2F));
            repl.add(new VarInsnNode(Opcodes.ILOAD, 12));
            repl.add(new VarInsnNode(Opcodes.ILOAD, 10));
            repl.add(new IntInsnNode(Opcodes.SIPUSH, 256));
            repl.add(new IntInsnNode(Opcodes.SIPUSH, 256));
            repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GGE, "blit", BLIT_10_DESC, false));
            tileMn.instructions.insertBefore(rt.get(tileMatch), repl);
            for (int k = 0; k < 17; k++) {
                tileMn.instructions.remove(rt.get(tileMatch + k));
            }
        }

        if (pieceMatch != -1) {
            InsnList repl = new InsnList();
            repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            repl.add(new FieldInsnNode(Opcodes.GETSTATIC, GUI_PIPELINE, "TEXTURED", GUI_PIPELINE_DESC));
            repl.add(new FieldInsnNode(Opcodes.GETSTATIC, chrome, "ATLAS", "L" + IDENTIFIER + ";"));
            repl.add(new VarInsnNode(Opcodes.ILOAD, 5));
            repl.add(new VarInsnNode(Opcodes.ILOAD, 6));
            repl.add(new VarInsnNode(Opcodes.ILOAD, 1));
            repl.add(new InsnNode(Opcodes.I2F));
            repl.add(new VarInsnNode(Opcodes.ILOAD, 2));
            repl.add(new InsnNode(Opcodes.I2F));
            repl.add(new VarInsnNode(Opcodes.ILOAD, 3));
            repl.add(new VarInsnNode(Opcodes.ILOAD, 4));
            repl.add(new IntInsnNode(Opcodes.SIPUSH, 256));
            repl.add(new IntInsnNode(Opcodes.SIPUSH, 256));
            repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GGE, "blit", BLIT_10_DESC, false));
            pieceMn.instructions.insertBefore(rp.get(pieceMatch), repl);
            for (int k = 0; k < 13; k++) {
                pieceMn.instructions.remove(rp.get(pieceMatch + k));
            }
        }

        Files.write(outFile, writeAndVerify(cn));
        return true;
    }

    // -------------------------------------------------------------------------
    // 2f. Create-Suite: ElectricAssembleButton.lambda$static$0 9-arg blit bug
    // -------------------------------------------------------------------------
    private static boolean patchElectricAssembleButton(Path inFile, Path outFile, boolean apply) throws Exception {
        byte[] orig = Files.readAllBytes(inFile);
        ClassNode cn = new ClassNode();
        new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);

        String owner = "com/tiestoettoet/create_train_parts/content/trains/catenary/ElectricAssembleButton";
        MethodNode mn = requireMethod(cn, "lambda$static$0", "(L" + GGE + ";II)V");
        List<AbstractInsnNode> r = realInsns(mn);

        for (AbstractInsnNode n : r) {
            if (isCall(n, Opcodes.INVOKEVIRTUAL, GGE, "blit", BLIT_10_DESC)) {
                verifyClass(orig);
                return false;
            }
        }

        // Unpatched (11 insns):
        //   0: aload 0, 1: getstatic ICON, 2: iload 1, 3: iload 2,
        //   4: iconst_0, 5: iconst_0, 6: ldc 24f, 7: ldc 16f, 8: ldc 24f, 9: ldc 16f,
        //   10: invokevirtual blit(Identifier, IIIIFFFF)V
        if (r.size() < 11
                || !isVar(r.get(0), Opcodes.ALOAD, 0)
                || !isField(r.get(1), Opcodes.GETSTATIC, owner, "ICON", "L" + IDENTIFIER + ";")
                || !isVar(r.get(2), Opcodes.ILOAD, 1)
                || !isVar(r.get(3), Opcodes.ILOAD, 2)
                || !isIntPush(r.get(4), 0)
                || !isIntPush(r.get(5), 0)
                || !isFloatPush(r.get(6), 24.0f)
                || !isFloatPush(r.get(7), 16.0f)
                || !isFloatPush(r.get(8), 24.0f)
                || !isFloatPush(r.get(9), 16.0f)
                || !isCall(r.get(10), Opcodes.INVOKEVIRTUAL, GGE, "blit", BLIT_9_DESC)) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: ElectricAssembleButton.lambda$static$0 9-arg blit not found");
        }
        if (!apply) return true;

        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        repl.add(new FieldInsnNode(Opcodes.GETSTATIC, GUI_PIPELINE, "TEXTURED", GUI_PIPELINE_DESC));
        repl.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "ICON", "L" + IDENTIFIER + ";"));
        repl.add(new VarInsnNode(Opcodes.ILOAD, 1));
        repl.add(new VarInsnNode(Opcodes.ILOAD, 2));
        repl.add(new InsnNode(Opcodes.FCONST_0));
        repl.add(new InsnNode(Opcodes.FCONST_0));
        repl.add(new IntInsnNode(Opcodes.BIPUSH, 24));
        repl.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        repl.add(new IntInsnNode(Opcodes.BIPUSH, 24));
        repl.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GGE, "blit", BLIT_10_DESC, false));

        mn.instructions.insertBefore(r.get(0), repl);
        for (int k = 0; k < 11; k++) {
            mn.instructions.remove(r.get(k));
        }
        Files.write(outFile, writeAndVerify(cn));
        return true;
    }

    // -------------------------------------------------------------------------
    // 2g. Create-Suite: CreatingSpace {Copper,Netherite}OxygenBacktankFirstPersonRenderer
    //     Guard unchecked AvatarRenderer/PlayerModel casts & replace FULL_BRIGHT with getLightCoords()
    // -------------------------------------------------------------------------
    private static boolean patchOxygenBacktankRenderer(Path inFile, Path outFile, boolean apply) throws Exception {
        byte[] orig = Files.readAllBytes(inFile);
        ClassNode cn = new ClassNode();
        new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);

        String eventCls = "net/neoforged/neoforge/client/event/RenderArmEvent";
        String avatarRenderer = "net/minecraft/client/renderer/entity/player/AvatarRenderer";
        String playerModel = "net/minecraft/client/model/player/PlayerModel";
        String entityRenderer = "net/minecraft/client/renderer/entity/EntityRenderer";
        String entityModel = "net/minecraft/client/model/EntityModel";
        MethodNode mn = requireMethod(cn, "onRenderPlayerHand", "(L" + eventCls + ";)V");

        boolean hasInstanceofAvatar = false;
        boolean hasInstanceofModel = false;
        boolean hasGetLightCoords = false;
        TypeInsnNode avatarCast = null;
        TypeInsnNode modelCast = null;
        LdcInsnNode fullBrightLdc = null;

        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti) {
                if (ti.getOpcode() == Opcodes.INSTANCEOF && avatarRenderer.equals(ti.desc)) hasInstanceofAvatar = true;
                if (ti.getOpcode() == Opcodes.INSTANCEOF && playerModel.equals(ti.desc)) hasInstanceofModel = true;
                if (ti.getOpcode() == Opcodes.CHECKCAST && avatarRenderer.equals(ti.desc)) avatarCast = ti;
                if (ti.getOpcode() == Opcodes.CHECKCAST && playerModel.equals(ti.desc)) modelCast = ti;
            }
            if (isCall(n, Opcodes.INVOKEVIRTUAL, eventCls, "getLightCoords", "()I")) {
                hasGetLightCoords = true;
            }
            if (n instanceof LdcInsnNode li && li.cst instanceof Integer iv && iv == 15728880) {
                fullBrightLdc = li;
            }
        }
        if (hasInstanceofAvatar && hasInstanceofModel && hasGetLightCoords && fullBrightLdc == null) {
            verifyClass(orig);
            return false;
        }
        if (avatarCast == null || modelCast == null || fullBrightLdc == null) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: unexpected bytecode in " + cn.name + ".onRenderPlayerHand");
        }
        if (!apply) return true;

        // Before `checkcast AvatarRenderer` (stack top: EntityRenderer; locals: [RenderArmEvent, Minecraft, LocalPlayer]):
        //   dup; instanceof AvatarRenderer; ifne lOk1; pop; return;
        //   lOk1: F_NEW [RenderArmEvent, Minecraft, LocalPlayer] [EntityRenderer]
        LabelNode lOk1 = new LabelNode();
        InsnList guard1 = new InsnList();
        guard1.add(new InsnNode(Opcodes.DUP));
        guard1.add(new TypeInsnNode(Opcodes.INSTANCEOF, avatarRenderer));
        guard1.add(new JumpInsnNode(Opcodes.IFNE, lOk1));
        guard1.add(new InsnNode(Opcodes.POP));
        guard1.add(new InsnNode(Opcodes.RETURN));
        guard1.add(lOk1);
        guard1.add(new FrameNode(
            Opcodes.F_NEW,
            3, new Object[]{eventCls, "net/minecraft/client/Minecraft", "net/minecraft/client/player/LocalPlayer"},
            1, new Object[]{entityRenderer}
        ));
        mn.instructions.insertBefore(avatarCast, guard1);

        // Before `checkcast PlayerModel` (stack top: EntityModel; locals: [RenderArmEvent, Minecraft, LocalPlayer, AvatarRenderer]):
        //   dup; instanceof PlayerModel; ifne lOk2; pop; return;
        //   lOk2: F_NEW [RenderArmEvent, Minecraft, LocalPlayer, AvatarRenderer] [EntityModel]
        LabelNode lOk2 = new LabelNode();
        InsnList guard2 = new InsnList();
        guard2.add(new InsnNode(Opcodes.DUP));
        guard2.add(new TypeInsnNode(Opcodes.INSTANCEOF, playerModel));
        guard2.add(new JumpInsnNode(Opcodes.IFNE, lOk2));
        guard2.add(new InsnNode(Opcodes.POP));
        guard2.add(new InsnNode(Opcodes.RETURN));
        guard2.add(lOk2);
        guard2.add(new FrameNode(
            Opcodes.F_NEW,
            4, new Object[]{eventCls, "net/minecraft/client/Minecraft", "net/minecraft/client/player/LocalPlayer", avatarRenderer},
            1, new Object[]{entityModel}
        ));
        mn.instructions.insertBefore(modelCast, guard2);

        // Replace `ldc 15728880` with `aload_0; invokevirtual RenderArmEvent.getLightCoords()I`
        InsnList lightInsns = new InsnList();
        lightInsns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        lightInsns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, eventCls, "getLightCoords", "()I", false));
        mn.instructions.insertBefore(fullBrightLdc, lightInsns);
        mn.instructions.remove(fullBrightLdc);

        Files.write(outFile, writeAndVerify(cn));
        return true;
    }

    // -------------------------------------------------------------------------
    // 3. Iris: IrisPipelines chain oalgo$orFallbackRenderVulkan after oalgo$orFallback
    // -------------------------------------------------------------------------
    private static boolean patchIrisPipelines(Path inFile, Path stubFile, Path outFile, boolean apply) throws Exception {
        byte[] orig = Files.readAllBytes(inFile);
        ClassNode cn = new ClassNode();
        new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);

        String owner = "net/irisshaders/iris/pipeline/IrisPipelines";
        String getDesc = "(Lnet/irisshaders/iris/pipeline/IrisRenderingPipeline;"
            + "Lcom/mojang/blaze3d/pipeline/RenderPipeline;"
            + "Lnet/irisshaders/iris/targets/WorldRenderTargets$Phase;)"
            + "Lnet/irisshaders/iris/pipeline/programs/ShaderKey;";
        String prevHelper = "oalgo$orFallback";
        String newHelper = "oalgo$orFallbackRenderVulkan";
        String helperDesc = "(Lnet/irisshaders/iris/pipeline/programs/ShaderKey;"
            + "Lnet/irisshaders/iris/pipeline/IrisRenderingPipeline;"
            + "Lcom/mojang/blaze3d/pipeline/RenderPipeline;Z)"
            + "Lnet/irisshaders/iris/pipeline/programs/ShaderKey;";

        MethodNode getPipeline = requireMethod(cn, "getPipeline", getDesc);
        boolean hasMarker = hasMethod(cn, "oalgo$xhbhRenderVulkanPatched", "()Z");
        boolean hasNewHelper = hasMethod(cn, newHelper, helperDesc);

        int newCallSites = 0;
        List<MethodInsnNode> prevCalls = new ArrayList<>();
        for (AbstractInsnNode n = getPipeline.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isCall(n, Opcodes.INVOKESTATIC, owner, newHelper, helperDesc)) newCallSites++;
            if (isCall(n, Opcodes.INVOKESTATIC, owner, prevHelper, helperDesc)) prevCalls.add((MethodInsnNode) n);
        }

        if (hasMarker && hasNewHelper && newCallSites == 2) {
            verifyClass(orig);
            return false;
        }
        if (prevCalls.size() != 2) {
            throw new IllegalStateException(
                "PRECONDITION_MISMATCH: expected 2 calls to IrisPipelines.oalgo$orFallback, found " + prevCalls.size());
        }
        if (!apply) return true;

        ClassNode stub = new ClassNode();
        new ClassReader(Files.readAllBytes(stubFile)).accept(stub, ClassReader.EXPAND_FRAMES);
        transplantMethod(cn, stub, newHelper, helperDesc);
        transplantMethod(cn, stub, "oalgo$xhbhRenderVulkanPatched", "()Z");

        // Right after each `invokestatic oalgo$orFallback`, stack top is ShaderKey.
        // Insert `aload 0; aload 1; iload 3; invokestatic oalgo$orFallbackRenderVulkan` before the existing `areturn`.
        for (MethodInsnNode call : prevCalls) {
            InsnList chain = new InsnList();
            chain.add(new VarInsnNode(Opcodes.ALOAD, 0));
            chain.add(new VarInsnNode(Opcodes.ALOAD, 1));
            chain.add(new VarInsnNode(Opcodes.ILOAD, 3));
            chain.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, newHelper, helperDesc, false));
            getPipeline.instructions.insert(call, chain);
        }

        Files.write(outFile, writeAndVerify(cn));
        return true;
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 4) {
            System.err.println("Usage: PatchXhbhRenderVulkan <check|apply> <target_id> <in_class> <out_class> [stub_class]");
            System.exit(2);
        }
        String mode = args[0];
        String target = args[1];
        Path inFile = Path.of(args[2]);
        Path outFile = Path.of(args[3]);
        Path stubFile = args.length >= 5 ? Path.of(args[4]) : null;
        boolean apply = mode.equals("apply");
        if (!apply && !mode.equals("check")) {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }

        boolean needsOrChanged;
        switch (target) {
            case "cpm_panel3d":
                needsOrChanged = patchCpmPanel3dImpl(inFile, Objects.requireNonNull(stubFile), outFile, apply);
                break;
            case "create_ponder_tag":
                needsOrChanged = patchPonderTag(inFile, outFile, apply);
                break;
            case "create_emote_text":
                needsOrChanged = patchEmoteText(inFile, outFile, apply);
                break;
            case "create_station_screen":
                needsOrChanged = patchStationScreen(inFile, outFile, apply);
                break;
            case "create_aeroworks_icons":
                needsOrChanged = patchAeroworksIcons(inFile, outFile, apply);
                break;
            case "create_nine_slice":
                needsOrChanged = patchNineSlice(inFile, outFile, apply);
                break;
            case "create_electric_assemble_button":
                needsOrChanged = patchElectricAssembleButton(inFile, outFile, apply);
                break;
            case "create_oxygen_backtank":
                needsOrChanged = patchOxygenBacktankRenderer(inFile, outFile, apply);
                break;
            case "iris_pipelines":
                needsOrChanged = patchIrisPipelines(inFile, Objects.requireNonNull(stubFile), outFile, apply);
                break;
            default:
                throw new IllegalArgumentException("Unknown target: " + target);
        }

        if (!apply) {
            System.out.println(needsOrChanged ? "NEEDS_PATCH" : "ALREADY_PATCHED");
            System.exit(needsOrChanged ? 1 : 0);
        } else {
            System.out.println(needsOrChanged ? "PATCHED" : "ALREADY_PATCHED");
            System.exit(0);
        }
    }
}
"""


def strip_manifest_digests(raw: bytes) -> bytes:
    """Remove signature digest entries from MANIFEST.MF when stripping JAR signatures."""
    text = raw.decode("utf-8", errors="replace")
    out_lines: list[str] = []
    skip_section = False
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        if stripped == "":
            skip_section = False
            out_lines.append(line)
            continue
        if line.startswith("Name: "):
            skip_section = True
            continue
        if skip_section or DIGEST_LINE_RE.match(stripped):
            continue
        out_lines.append(line)
    result = "".join(out_lines).rstrip("\r\n") + "\r\n\r\n"
    return result.encode("utf-8")


def rewrite_jar_preserving_stored(jar_path: Path, replacements: dict[str, bytes]) -> None:
    """Atomically rewrite a JAR preserving exact ZIP_STORED compression, order, dates, and attributes."""
    tmp_path = jar_path.with_name(jar_path.name + ".xhbh.tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            has_sigs = any(is_signature_entry(zi.filename) for zi in zin.infolist())
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for zi in zin.infolist():
                    if zi.filename in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {zi.filename}")
                    seen.add(zi.filename)
                    if has_sigs and is_signature_entry(zi.filename):
                        continue
                    data = replacements.get(zi.filename)
                    if data is None:
                        data = zin.read(zi.filename)
                        if has_sigs and zi.filename == "META-INF/MANIFEST.MF":
                            data = strip_manifest_digests(data)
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


def compile_patcher_and_stubs(work_dir: Path, javac: str, asm_cp: str) -> tuple[Path, Path]:
    stub_src_dir = work_dir / "stub_src"
    stub_out_dir = work_dir / "stub_out"
    patcher_dir = work_dir / "patcher"
    stub_src_dir.mkdir(parents=True, exist_ok=True)
    stub_out_dir.mkdir(parents=True, exist_ok=True)
    patcher_dir.mkdir(parents=True, exist_ok=True)

    stub_files: list[str] = []
    for rel, src in STUB_SOURCES.items():
        p = stub_src_dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(src.lstrip("\n"), encoding="utf-8")
        stub_files.append(str(p))

    r1 = subprocess.run(
        [javac, "--release", "21", "-d", str(stub_out_dir), *stub_files],
        capture_output=True,
        text=True,
    )
    if r1.returncode != 0:
        raise RuntimeError(f"Stub javac failed:\n{r1.stdout}\n{r1.stderr}")

    patcher_java = patcher_dir / "PatchXhbhRenderVulkan.java"
    patcher_java.write_text(PATCHER_JAVA.lstrip("\n"), encoding="utf-8")
    r2 = subprocess.run(
        [javac, "--release", "21", "-cp", asm_cp, "-d", str(patcher_dir), str(patcher_java)],
        capture_output=True,
        text=True,
    )
    if r2.returncode != 0:
        raise RuntimeError(f"Patcher javac failed:\n{r2.stdout}\n{r2.stderr}")

    return patcher_dir, stub_out_dir


def resolve_jar_targets(raw_paths: list[str]) -> dict[str, Path]:
    resolved: dict[str, Path] = {}
    for raw in raw_paths:
        p = Path(raw)
        if not p.exists():
            raise FileNotFoundError(f"Path does not exist: {p}")
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    resolved[name] = cand
        elif p.is_file():
            if p.name in TARGET_JARS:
                resolved[p.name] = p
            else:
                # Match by class content if renamed temp copy
                with zipfile.ZipFile(p, "r") as zf:
                    names = set(zf.namelist())
                if CPM_TARGETS[0] in names:
                    resolved[CPM_JAR] = p
                elif CREATE_SUITE_TARGETS[0] in names:
                    resolved[CREATE_SUITE_JAR] = p
                elif IRIS_TARGETS[0] in names:
                    resolved[IRIS_JAR] = p
                else:
                    raise ValueError(f"Unrecognized target JAR: {p}")
    if not resolved:
        raise FileNotFoundError(
            f"None of target JARs {TARGET_JARS} found in provided paths: {raw_paths}"
        )
    return resolved


def jar_patch_specs(jar_key: str, stub_out_dir: Path) -> list[tuple[str, str, Path | None]]:
    if jar_key == CPM_JAR:
        return [
            (
                "cpm_panel3d",
                "com/tom/cpm/client/Panel3dImpl.class",
                stub_out_dir / "com/tom/cpm/client/Panel3dImpl.class",
            ),
        ]
    if jar_key == CREATE_SUITE_JAR:
        return [
            ("create_ponder_tag", "net/createmod/ponder/api/client/registration/PonderTag.class", None),
            ("create_emote_text", "com/modpack/linktablet/client/EmoteText.class", None),
            ("create_station_screen", "com/simibubi/create/content/trains/station/StationScreen.class", None),
            ("create_aeroworks_icons", "com/mred231/aeroworks/foundation/gui/AeroworksIcons.class", None),
            ("create_nine_slice", "com/modpack/linktablet/client/screen/chrome/NineSlice.class", None),
            (
                "create_electric_assemble_button",
                "com/tiestoettoet/create_train_parts/content/trains/catenary/ElectricAssembleButton.class",
                None,
            ),
            (
                "create_oxygen_backtank",
                "com/rae/creatingspace/content/life_support/spacesuit/CopperOxygenBacktankFirstPersonRenderer.class",
                None,
            ),
            (
                "create_oxygen_backtank",
                "com/rae/creatingspace/content/life_support/spacesuit/NetheriteOxygenBacktankFirstPersonRenderer.class",
                None,
            ),
        ]
    if jar_key == IRIS_JAR:
        return [
            (
                "iris_pipelines",
                "net/irisshaders/iris/pipeline/IrisPipelines.class",
                stub_out_dir / "net/irisshaders/iris/pipeline/IrisPipelines.class",
            ),
        ]
    raise ValueError(f"Unknown jar_key: {jar_key}")


def process_jar(
    mode: str,
    jar_key: str,
    jar_path: Path,
    java_exe: str,
    run_cp: str,
    stub_out_dir: Path,
    work_dir: Path,
) -> tuple[bool, bool]:
    """Return (needs_patch_in_check, modified_in_apply)."""
    specs = jar_patch_specs(jar_key, stub_out_dir)
    replacements: dict[str, bytes] = {}
    any_needs = False

    with zipfile.ZipFile(jar_path, "r") as zf:
        available = set(zf.namelist())
        for idx, (target_id, entry_name, stub_path) in enumerate(specs):
            if entry_name not in available:
                raise RuntimeError(f"Missing expected class entry {entry_name} in {jar_path.name}")
            in_cls = work_dir / f"{jar_key}_{idx}_in.class"
            out_cls = work_dir / f"{jar_key}_{idx}_out.class"
            in_cls.write_bytes(zf.read(entry_name))
            cmd = [
                java_exe,
                "-cp",
                run_cp,
                "PatchXhbhRenderVulkan",
                mode,
                target_id,
                str(in_cls),
                str(out_cls),
            ]
            if stub_path is not None:
                cmd.append(str(stub_path))
            res = subprocess.run(cmd, capture_output=True, text=True)
            status = res.stdout.strip()
            if mode == "check":
                if res.returncode == 0:
                    print(f"  [OK] {jar_path.name} :: {entry_name} -> {status}")
                elif res.returncode == 1:
                    print(f"  [NEEDS_PATCH] {jar_path.name} :: {entry_name} -> {status}")
                    any_needs = True
                else:
                    raise RuntimeError(
                        f"Check failed for {jar_path.name} :: {entry_name} (rc={res.returncode}):\n"
                        f"{res.stdout}\n{res.stderr}"
                    )
            else:
                if res.returncode != 0:
                    raise RuntimeError(
                        f"Apply failed for {jar_path.name} :: {entry_name} (rc={res.returncode}):\n"
                        f"{res.stdout}\n{res.stderr}"
                    )
                if status == "PATCHED":
                    replacements[entry_name] = out_cls.read_bytes()
                    print(f"  [PATCHED] {jar_path.name} :: {entry_name}")
                else:
                    print(f"  [ALREADY_PATCHED] {jar_path.name} :: {entry_name}")

    if mode == "apply" and replacements:
        before_sha = sha256_file(jar_path)
        rewrite_jar_preserving_stored(jar_path, replacements)
        after_sha = sha256_file(jar_path)
        print(
            f"[APPLIED] {jar_path.name}: {len(replacements)} class(es) updated "
            f"(sha256 {before_sha[:12]} -> {after_sha[:12]})"
        )
        return False, True

    if mode == "apply":
        verify_zip_integrity(jar_path)
        print(f"[UP_TO_DATE] {jar_path.name}: already patched")
    return any_needs, False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Deterministic, idempotent ASM patcher for XHBH Render/Vulkan bugs (MC 26.4)."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Check whether target JAR(s) are patched.")
    group.add_argument("--apply", action="store_true", help="Apply patches idempotently to target JAR(s).")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9.x JARs.")
    parser.add_argument("paths", nargs="+", help="Target JAR file(s) and/or mods directory.")
    args = parser.parse_args(argv)

    mode = "check" if args.check else "apply"
    try:
        targets = resolve_jar_targets(args.paths)
        javac_exe, java_exe = find_java_tools()
        asm_cp = find_asm_classpath(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="xhbh_render_vk_") as tmp:
            work_dir = Path(tmp)
            patcher_dir, stub_out_dir = compile_patcher_and_stubs(work_dir, javac_exe, asm_cp)
            run_cp = os.pathsep.join([str(patcher_dir), asm_cp])
            any_unpatched = False
            for jar_key in TARGET_JARS:
                if jar_key not in targets:
                    continue
                needs, _ = process_jar(
                    mode, jar_key, targets[jar_key], java_exe, run_cp, stub_out_dir, work_dir
                )
                if needs:
                    any_unpatched = True
        if mode == "check":
            return 1 if any_unpatched else 0
        return 0
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
