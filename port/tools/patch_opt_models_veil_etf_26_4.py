#!/usr/bin/env python3
"""OalgoCraft MC 26.4 / Java 25 Slice 6 optimization patcher (Wave 1 + Wave 2 Spark Strike):
  1. sable-neoforge-26.4-2.0.7.jar -> nested META-INF/jarjar/veil-neoforge-26.4-4.4.1.jar (ZIP_STORED):
     - VeilBloomRenderer.tryEnable(): removes eager 26.74 MiB RGBA16_FLOAT ensureTarget() call
       (acquire() already allocates lazily on first bloom draw when Iris shaders are off).
     - NativeBloomTarget: caches List.of(color(0).view()) in <init> and static ZERO Vector4f for clears.
     - NativeBloomTarget$Lease.prepare(): reuses NativeBloomTarget.oalgo$ZERO instead of new Vector4f(0).
     - [Wave 2] VeilFirstPersonRenderer.oalgo$shouldSkipNativeHand() + PipelineGameRendererMixin.veil$renderNativeHand():
       fixes null IrisCompat.INSTANCE via cached MethodHandle to IrisApi.getInstance().isShaderPackInUse() (zero hard
       Iris dep) AND skips NativeFirstPersonPass when no Veil core/first_person post-processing pipeline is active
       (eliminates ~19.11% Render thread / 18.48% vkWaitSemaphores stall in both shader and non-shader modes!).
  2. ETF-EMF-Suite-26.4.jar:
     - ETFManager: coalesces duplicate resetInstance() reload storms within 500ms when pack list is unchanged;
       adds oalgo$clearPerWorldCaches() for disconnect; suppresses duplicate "emissive suffixes loaded" INFO logs.
     - MixinMinecraftClient.etf$injected(): calls oalgo$clearPerWorldCaches() instead of full resetInstance() on disconnect.
     - BlocksProperty.getFromStateBlockNameWithStateData(): replaces double-Stream + toList() + Collectors.joining()
       with zero-stream StringBuilder loop + bounded ConcurrentHashMap<BlockState, String> cache (cleared on reset).
     - ItemProperty.testEntityInternal(): replaces single-element Set.stream().anyMatch(...) with zero-stream helper.
     - [Wave 2] ETFState.insertETFDataIntoVertexConsumer(): skips during Iris shadow pass via cached MethodHandle to
       ShadowRenderingState.areShadowsCurrentlyBeingRendered() (zero hard Iris dep) + null (provider, renderType) fast-path.
     - [Wave 2] MixinBufferBuilder.etf$initETFVertexConsumer(): replaces Optional.ifPresent(capturing lambda) with
       inline isPresent()/get() (zero lambda alloc per vertex consumer init; zero new members on @Mixin class).
  3. GeckoLib-Suite-26.4.jar:
     - AnimationProcessor.extractControllerStates(): skips ObjectArrayList(0) + toArray(new ControllerState[0])
       when controllers map is empty (reuses static ControllerState[0]).
     - AnimationProcessor.createBoneSnapshots(): reuses ThreadLocal<ObjectOpenHashSet<String>> scratch set.
  4. SkyAesthetics-Suite-26.4.jar:
     - DimensionRenderer: reuses render-thread PoseStack, temp GpuBuffer ArrayList (Compat264 copies & clears),
       Vector4f/Vector3f/Matrix4f for writeTransformCopy callsites, 3x Quaternionf for renderSkybox rotations,
       and per-slot Vector3f[14] scratch for renderOneShootingStar.
     - ConstellationRenderer.renderOne(): reuses render-thread Vector4f/Vector3f/Matrix4f for writeTransformCopy.
  5. Fzzy-Effects-Suite-26.4.jar:
     - ConfigApiImpl.getWrapperLookup$fzzy_config(): double-checked synchronized init (prevents parallel workers
       racing to build VanillaRegistries.createReloadableLookup twice) + cached static Field lookups.
     - EntityTickerManager.removeTickerFromEntity(): early return if entityId is not in TRACKED_ENTITIES.
     - BlockStateBaseMixin.subtleEffects$findProperty(): replaces stream().filter().findFirst() with hasProperty().
  6. Safe asset hygiene (preserves ALL neoforge.mods.toml bannerFile/iconFile/logoFile references!):
     - Removes zero-ref VisualsQoL-Shared-Suite-26.4.jar!/CHANGELOG.md (45,639 B).
     - Downscales oversized referenced root banners (>512px wide) and icons (>256px) using pure JDK ImageIO/Graphics2D.

Strict ASM invariants:
  - ClassWriter(cr, ClassWriter.COMPUTE_MAXS) ONLY (never COMPUTE_FRAMES / EXPAND_FRAMES).
  - Explicit FrameNode on every inserted branch target.
  - Inline CheckClassAdapter + BasicVerifier verification on every rewritten class.
  - Preserves ZIP_STORED on META-INF/jarjar/*.jar (both outer sable and inner veil), strips .SF/.RSA/.DSA/.EC.
  - Deterministic, idempotent, atomic replace with Windows retry backoff.

Usage:
  py -3.14 port/tools/patch_opt_models_veil_etf_26_4.py --mods <dir> --check
  py -3.14 port/tools/patch_opt_models_veil_etf_26_4.py --mods <dir> --apply
"""

from __future__ import annotations

import argparse
import io
import os
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (  # noqa: E402
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

FIXED_DT = (2026, 1, 1, 0, 0, 0)

SABLE_JAR = "sable-neoforge-26.4-2.0.7.jar"
VEIL_INNER = "META-INF/jarjar/veil-neoforge-26.4-4.4.1.jar"
ETF_JAR = "ETF-EMF-Suite-26.4.jar"
GECKO_JAR = "GeckoLib-Suite-26.4.jar"
SKY_JAR = "SkyAesthetics-Suite-26.4.jar"
FZZY_JAR = "Fzzy-Effects-Suite-26.4.jar"
VQ_JAR = "VisualsQoL-Shared-Suite-26.4.jar"

ASSET_MARKER = "META-INF/oalgo_opt_s6_assets_v1"

# (entry_name, marker_bytes) for fast --check
VEIL_CHECKS = (
    ("foundry/veil/impl/client/render/pipeline/VeilBloomRenderer.class", b"oalgo$bloomLazyV1"),
    ("foundry/veil/api/client/render/gpu/NativeBloomTarget.class", b"oalgo$bloomTargetOptV1"),
    ("foundry/veil/api/client/render/gpu/NativeBloomTarget$Lease.class", b"oalgo$bloomLeaseOptV1"),
    ("foundry/veil/impl/client/render/pipeline/VeilFirstPersonRenderer.class", b"oalgo$vfpOptV2"),
    ("foundry/veil/mixin/pipeline/client/PipelineGameRendererMixin.class", b"oalgo$shouldSkipNativeHand"),
)
JAR_CHECKS: dict[str, tuple[tuple[str, bytes], ...]] = {
    ETF_JAR: (
        ("traben/entity_texture_features/features/ETFManager.class", b"oalgo$etfOptV1"),
        ("traben/entity_texture_features/mixin/mixins/reloading/MixinMinecraftClient.class", b"oalgo$clearPerWorldCaches"),
        ("traben/entity_texture_features/features/property_reading/properties/optifine_properties/BlocksProperty.class", b"oalgo$blocksOptV1"),
        ("traben/entity_texture_features/features/property_reading/properties/etf_properties/ItemProperty.class", b"oalgo$itemOptV1"),
        ("traben/entity_texture_features/features/state/ETFState.class", b"oalgo$etfStateOptV2"),
    ),
    GECKO_JAR: (
        ("com/geckolib/animation/AnimationProcessor.class", b"oalgo$geckoOptV1"),
    ),
    SKY_JAR: (
        ("fr/tathan/sky_aesthetics/client/DimensionRenderer.class", b"oalgo$skyOptV1"),
        ("fr/tathan/sky_aesthetics/client/ConstellationRenderer.class", b"oalgo$constOptV1"),
    ),
    FZZY_JAR: (
        ("me/fzzyhmstrs/fzzy_config/impl/ConfigApiImpl.class", b"oalgo$fzzyCfgOptV1"),
        ("einstein/subtle_effects/ticking/tickers/entity/EntityTickerManager.class", b"oalgo$etmOptV1"),
        ("einstein/subtle_effects/mixin/client/block/BlockStateBaseMixin.class", b"oalgo$bsbOptV1"),
    ),
}
ASSET_RULES: dict[str, dict[str, tuple[str, int, int]]] = {
    FZZY_JAR: {
        "banner.png": ("resize", 512, 512),
        "pack.png": ("resize", 256, 256),
    },
    GECKO_JAR: {
        "geckolib_banner.png": ("resize", 512, 512),
        "logo.png": ("resize", 256, 256),
        "geckolib_icon.png": ("resize", 256, 256),
    },
    VQ_JAR: {
        "CHANGELOG.md": ("delete", 0, 0),
        "banner.png": ("resize", 512, 512),
    },
    SKY_JAR: {
        "logo.png": ("resize", 256, 256),
    },
}

TRANSFORMER_JAVA = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.awt.*;
import java.awt.image.BufferedImage;
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.List;
import javax.imageio.ImageIO;

public final class Slice6Patcher {
    private static final int SYN_PRIV_STAT_FIN = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC;
    private static final int SYN_PRIV_STAT = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;
    private static final int SYN_PUB_STAT = Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;
    private static final int SYN_PKG_STAT_FIN = Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC;
    private static final int SYN_PRIV = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        if ("resize".equals(mode)) {
            Path inP = Path.of(args[1]);
            Path outP = Path.of(args[2]);
            int maxW = Integer.parseInt(args[3]);
            int maxH = Integer.parseInt(args[4]);
            BufferedImage src = ImageIO.read(inP.toFile());
            if (src == null) {
                throw new IOException("ImageIO.read returned null for " + inP);
            }
            int w = src.getWidth();
            int h = src.getHeight();
            if (w <= maxW && h <= maxH) {
                Files.copy(inP, outP, StandardCopyOption.REPLACE_EXISTING);
                return;
            }
            double scale = Math.min((double) maxW / w, (double) maxH / h);
            int nw = Math.max(1, (int) Math.round(w * scale));
            int nh = Math.max(1, (int) Math.round(h * scale));
            int imgType = src.getColorModel().hasAlpha() ? BufferedImage.TYPE_INT_ARGB : BufferedImage.TYPE_INT_RGB;
            BufferedImage dst = new BufferedImage(nw, nh, imgType);
            Graphics2D g = dst.createGraphics();
            g.setRenderingHint(RenderingHints.KEY_INTERPOLATION, RenderingHints.VALUE_INTERPOLATION_BICUBIC);
            g.setRenderingHint(RenderingHints.KEY_RENDERING, RenderingHints.VALUE_RENDER_QUALITY);
            g.setRenderingHint(RenderingHints.KEY_ANTIALIASING, RenderingHints.VALUE_ANTIALIAS_ON);
            g.drawImage(src, 0, 0, nw, nh, null);
            g.dispose();
            ImageIO.write(dst, "png", outP.toFile());
            System.out.println("RESIZED " + inP.getFileName() + " " + w + "x" + h + " -> " + nw + "x" + nh
                    + " (" + Files.size(inP) + " -> " + Files.size(outP) + " B)");
            return;
        }
        String target = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);
        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        switch (target) {
            case "veil_bloom" -> patchVeilBloomRenderer(cn);
            case "veil_target" -> patchNativeBloomTarget(cn);
            case "veil_lease" -> patchNativeBloomLease(cn);
            case "veil_fp" -> patchVeilFirstPersonRenderer(cn);
            case "veil_pgr_mixin" -> patchVeilPipelineGameRendererMixin(cn);
            case "etf_mgr" -> patchEtfManager(cn);
            case "etf_mc" -> patchEtfMixinMc(cn);
            case "etf_blocks" -> patchEtfBlocksProperty(cn);
            case "etf_item" -> patchEtfItemProperty(cn);
            case "etf_state" -> patchEtfState(cn);
            case "etf_bb_mixin" -> patchEtfMixinBufferBuilder(cn);
            case "gecko_ap" -> patchGeckoAnimationProcessor(cn);
            case "sky_dim" -> patchSkyDimensionRenderer(cn);
            case "sky_const" -> patchSkyConstellationRenderer(cn);
            case "fzzy_cfg" -> patchFzzyConfigApiImpl(cn);
            case "fzzy_etm" -> patchFzzyEntityTickerManager(cn);
            case "fzzy_bsb" -> patchFzzyBlockStateBaseMixin(cn);
            default -> throw new IllegalArgumentException("Unknown target: " + target);
        }

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out, target);
        Files.write(outPath, out);
        System.out.println("PATCHED " + target + " (" + raw.length + " -> " + out.length + " B)");
    }

    private static void verifyClass(byte[] bytes, String label) throws Exception {
        // 1. Structural verification via CheckClassAdapter (handles missing MC classpath cleanly)
        ClassReader cr = new ClassReader(bytes);
        StringWriter sw = new StringWriter();
        cr.accept(new CheckClassAdapter(new ClassNode(), false), 0);
        // 2. Method-level dataflow/type verification via Analyzer<BasicValue> (no classloading required)
        ClassNode checkNode = new ClassNode();
        cr.accept(checkNode, 0);
        Set<String> seenMethods = new HashSet<>();
        Set<String> seenFields = new HashSet<>();
        for (FieldNode fn : checkNode.fields) {
            if (!seenFields.add(fn.name + ":" + fn.desc)) {
                throw new IllegalStateException("Duplicate field in " + label + ": " + fn.name + ":" + fn.desc);
            }
        }
        for (MethodNode mn : checkNode.methods) {
            if (!seenMethods.add(mn.name + mn.desc)) {
                throw new IllegalStateException("Duplicate method in " + label + ": " + mn.name + mn.desc);
            }
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(checkNode.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed in " + label + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) if (f.name.equals(name)) return true;
        return false;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return true;
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return m;
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static void addMarker(ClassNode cn, String name) {
        if (!hasField(cn, name)) {
            cn.fields.add(new FieldNode(SYN_PRIV_STAT_FIN, name, "Z", null, Boolean.TRUE));
        }
    }

    private static MethodNode ensureClinit(ClassNode cn) {
        for (MethodNode m : cn.methods) {
            if ("<clinit>".equals(m.name) && "()V".equals(m.desc)) return m;
        }
        MethodNode clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(clinit);
        return clinit;
    }

    private static void prependInsn(MethodNode mn, InsnList il) {
        mn.instructions.insert(il);
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n.getOpcode() < 0)) n = n.getNext();
        return n;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && (n.getOpcode() < 0)) n = n.getPrevious();
        return n;
    }

    private static void removeRange(InsnList list, AbstractInsnNode start, AbstractInsnNode endInclusive) {
        AbstractInsnNode cur = start;
        while (true) {
            AbstractInsnNode nxt = cur.getNext();
            list.remove(cur);
            if (cur == endInclusive) break;
            cur = nxt;
        }
    }

    // ------------------------------------------------------------------ 1. VEIL BLOOM
    private static void patchVeilBloomRenderer(ClassNode cn) {
        if (hasField(cn, "oalgo$bloomLazyV1")) return;
        MethodNode mn = findMethod(cn, "tryEnable", "()V");
        int replaced = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals("foundry/veil/impl/client/render/pipeline/VeilBloomRenderer")
                    && mi.name.equals("ensureTarget")
                    && mi.desc.equals("()V")) {
                mn.instructions.set(mi, new InsnNode(Opcodes.NOP));
                replaced++;
            }
        }
        if (replaced != 1) {
            throw new IllegalStateException("VeilBloomRenderer.tryEnable ensureTarget hits=" + replaced + " (expected 1)");
        }
        addMarker(cn, "oalgo$bloomLazyV1");
    }

    private static void patchNativeBloomTarget(ClassNode cn) {
        if (hasField(cn, "oalgo$bloomTargetOptV1")) return;
        // Static ZERO Vector4f shared with NativeBloomTarget$Lease
        if (!hasField(cn, "oalgo$ZERO")) {
            cn.fields.add(new FieldNode(SYN_PKG_STAT_FIN, "oalgo$ZERO", "Lorg/joml/Vector4f;", null, null));
        }
        if (!hasField(cn, "oalgo$colorViews")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$colorViews", "Ljava/util/List;", null, null));
        }
        MethodNode clinit = ensureClinit(cn);
        InsnList initZero = new InsnList();
        initZero.add(new TypeInsnNode(Opcodes.NEW, "org/joml/Vector4f"));
        initZero.add(new InsnNode(Opcodes.DUP));
        initZero.add(new InsnNode(Opcodes.FCONST_0));
        initZero.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "org/joml/Vector4f", "<init>", "(F)V", false));
        initZero.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$ZERO", "Lorg/joml/Vector4f;"));
        prependInsn(clinit, initZero);

        // Cache List.of(this.color.color(0).view()) before every RETURN in <init>
        MethodNode ctor = findMethod(cn, "<init>", "(Lcom/mojang/renderpearl/api/device/GpuDevice;II)V");
        int ctorSites = 0;
        for (AbstractInsnNode n = ctor.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                InsnList il = new InsnList();
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "color", "Lfoundry/veil/api/client/render/gpu/GpuFramebuffer;"));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "foundry/veil/api/client/render/gpu/GpuFramebuffer", "color", "(I)Lfoundry/veil/api/client/render/gpu/GpuFramebuffer$Attachment;", false));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "foundry/veil/api/client/render/gpu/GpuFramebuffer$Attachment", "view", "()Lcom/mojang/renderpearl/api/textures/GpuTextureView;", false));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "(Ljava/lang/Object;)Ljava/util/List;", true));
                il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$colorViews", "Ljava/util/List;"));
                ctor.instructions.insertBefore(n, il);
                ctorSites++;
            }
        }
        if (ctorSites == 0) throw new IllegalStateException("NativeBloomTarget.<init> had no RETURN");

        // Replace this.color.color(0).view() + List.of(...) in acquire()
        MethodNode acq = findMethod(cn, "acquire", "(Lcom/mojang/renderpearl/api/textures/GpuTextureView;)Lfoundry/veil/api/client/render/rendertype/NativeRenderTypeOutput$Target;");
        int acqHits = 0;
        for (AbstractInsnNode n = acq.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals("java/util/List")
                    && mi.name.equals("of")
                    && mi.desc.equals("(Ljava/lang/Object;)Ljava/util/List;")) {
                AbstractInsnNode mView = prevReal(mi.getPrevious());
                AbstractInsnNode mColor = prevReal(mView.getPrevious());
                AbstractInsnNode iconst0 = prevReal(mColor.getPrevious());
                AbstractInsnNode gfColor = prevReal(iconst0.getPrevious());
                AbstractInsnNode aload0 = prevReal(gfColor.getPrevious());
                if (aload0 != null && aload0.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) aload0).var == 0
                        && gfColor instanceof FieldInsnNode fi && fi.name.equals("color")
                        && iconst0.getOpcode() == Opcodes.ICONST_0
                        && mColor instanceof MethodInsnNode mc && mc.name.equals("color")
                        && mView instanceof MethodInsnNode mv && mv.name.equals("view")) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    rep.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$colorViews", "Ljava/util/List;"));
                    acq.instructions.insertBefore(aload0, rep);
                    removeRange(acq.instructions, aload0, mi);
                    acqHits++;
                    break;
                }
            }
        }
        if (acqHits != 1) throw new IllegalStateException("NativeBloomTarget.acquire List.of hits=" + acqHits);

        // Replace new Vector4f(0.0f) in clearRendered
        MethodNode clr = findMethod(cn, "clearRendered", "(Lcom/mojang/renderpearl/api/commands/CommandEncoder;)V");
        int clrHits = replaceNewZeroVec4(clr, cn.name);
        if (clrHits != 1) throw new IllegalStateException("NativeBloomTarget.clearRendered Vector4f hits=" + clrHits);
        addMarker(cn, "oalgo$bloomTargetOptV1");
    }

    private static void patchNativeBloomLease(ClassNode cn) {
        if (hasField(cn, "oalgo$bloomLeaseOptV1")) return;
        MethodNode prep = findMethod(cn, "prepare", "(Lcom/mojang/renderpearl/api/commands/CommandEncoder;)V");
        int hits = replaceNewZeroVec4(prep, "foundry/veil/api/client/render/gpu/NativeBloomTarget");
        if (hits != 1) throw new IllegalStateException("NativeBloomTarget$Lease.prepare Vector4f hits=" + hits);
        addMarker(cn, "oalgo$bloomLeaseOptV1");
    }

    // ------------------------------------------------------------------ 1b. VEIL FIRST-PERSON SKIP (WAVE 2)
    private static void patchVeilFirstPersonRenderer(ClassNode cn) {
        if (hasField(cn, "oalgo$vfpOptV2")) return;
        cn.fields.add(new FieldNode(SYN_PRIV_STAT | Opcodes.ACC_VOLATILE, "oalgo$irisProbed", "Z", null, null));
        cn.fields.add(new FieldNode(SYN_PRIV_STAT, "oalgo$irisGetInst", "Ljava/lang/invoke/MethodHandle;", null, null));
        cn.fields.add(new FieldNode(SYN_PRIV_STAT, "oalgo$irisInUse", "Ljava/lang/invoke/MethodHandle;", null, null));

        // private static void oalgo$probeIris()V — zero hard Iris dep, caches MethodHandles adapted to Object / (Object)Z
        MethodNode probe = new MethodNode(SYN_PRIV_STAT, "oalgo$probeIris", "()V", null, null);
        {
            LabelNode tryS = new LabelNode(), tryE = new LabelNode(), catchH = new LabelNode(), done = new LabelNode();
            probe.tryCatchBlocks.add(new TryCatchBlockNode(tryS, tryE, catchH, "java/lang/Throwable"));
            InsnList il = probe.instructions;
            il.add(tryS);
            // Class<?> cls = Class.forName("net.irisshaders.iris.api.v0.IrisApi");
            il.add(new LdcInsnNode("net.irisshaders.iris.api.v0.IrisApi"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            // MethodHandles.Lookup lk = MethodHandles.publicLookup();
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/invoke/MethodHandles", "publicLookup", "()Ljava/lang/invoke/MethodHandles$Lookup;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            // MethodHandle g = lk.unreflect(cls.getMethod("getInstance", new Class[0])).asType(MethodType.methodType(Object.class));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new LdcInsnNode("getInstance"));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/invoke/MethodHandles$Lookup", "unreflect", "(Ljava/lang/reflect/Method;)Ljava/lang/invoke/MethodHandle;", false));
            il.add(new LdcInsnNode(Type.getType("Ljava/lang/Object;")));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/invoke/MethodType", "methodType", "(Ljava/lang/Class;)Ljava/lang/invoke/MethodType;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/invoke/MethodHandle", "asType", "(Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/MethodHandle;", false));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$irisGetInst", "Ljava/lang/invoke/MethodHandle;"));
            // MethodHandle u = lk.unreflect(cls.getMethod("isShaderPackInUse", new Class[0])).asType(MethodType.methodType(boolean.class, Object.class));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new LdcInsnNode("isShaderPackInUse"));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/invoke/MethodHandles$Lookup", "unreflect", "(Ljava/lang/reflect/Method;)Ljava/lang/invoke/MethodHandle;", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "TYPE", "Ljava/lang/Class;"));
            il.add(new LdcInsnNode(Type.getType("Ljava/lang/Object;")));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/invoke/MethodType", "methodType", "(Ljava/lang/Class;Ljava/lang/Class;)Ljava/lang/invoke/MethodType;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/invoke/MethodHandle", "asType", "(Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/MethodHandle;", false));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$irisInUse", "Ljava/lang/invoke/MethodHandle;"));
            il.add(tryE);
            il.add(new JumpInsnNode(Opcodes.GOTO, done));
            il.add(catchH);
            il.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$irisGetInst", "Ljava/lang/invoke/MethodHandle;"));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$irisInUse", "Ljava/lang/invoke/MethodHandle;"));
            il.add(done);
            il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$irisProbed", "Z"));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(probe);
        }

        // private static boolean oalgo$isIrisShaderPackInUse()Z
        MethodNode irisInUse = new MethodNode(SYN_PRIV_STAT, "oalgo$isIrisShaderPackInUse", "()Z", null, null);
        {
            LabelNode probed = new LabelNode(), tryS = new LabelNode(), tryE = new LabelNode(), catchH = new LabelNode(), retFalse = new LabelNode();
            irisInUse.tryCatchBlocks.add(new TryCatchBlockNode(tryS, tryE, catchH, "java/lang/Throwable"));
            InsnList il = irisInUse.instructions;
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$irisProbed", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFNE, probed));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$probeIris", "()V", false));
            il.add(probed);
            il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$irisInUse", "Ljava/lang/invoke/MethodHandle;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$irisGetInst", "Ljava/lang/invoke/MethodHandle;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
            il.add(tryS);
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/invoke/MethodHandle", "invokeExact", "()Ljava/lang/Object;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/invoke/MethodHandle", "invokeExact", "(Ljava/lang/Object;)Z", false));
            il.add(tryE);
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(catchH);
            il.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new InsnNode(Opcodes.POP));
            il.add(retFalse);
            il.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(irisInUse);
        }

        // private static boolean oalgo$hasActiveFirstPersonPipeline()Z — zero-stream loop over getActivePipelines()
        MethodNode hasFp = new MethodNode(SYN_PRIV_STAT, "oalgo$hasActiveFirstPersonPipeline", "()Z", null, null);
        {
            LabelNode tryS = new LabelNode(), tryE = new LabelNode(), catchH = new LabelNode();
            LabelNode loop = new LabelNode(), next = new LabelNode(), retFalse = new LabelNode();
            hasFp.tryCatchBlocks.add(new TryCatchBlockNode(tryS, tryE, catchH, "java/lang/Throwable"));
            InsnList il = hasFp.instructions;
            il.add(tryS);
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "foundry/veil/api/client/render/VeilRenderSystem", "renderer", "()Lfoundry/veil/api/client/render/VeilRenderer;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "foundry/veil/api/client/render/VeilRenderer", "getPostProcessingManager", "()Lfoundry/veil/api/client/render/post/PostProcessingManager;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "foundry/veil/api/client/render/post/PostProcessingManager", "getActivePipelines", "()Ljava/util/List;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 1));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 2));
            il.add(loop);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, retFalse));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "FIRST_PERSON", "Lnet/minecraft/resources/Identifier;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "foundry/veil/api/client/render/post/PostProcessingManager$ProfileEntry"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "foundry/veil/api/client/render/post/PostProcessingManager$ProfileEntry", "getPipeline", "()Lnet/minecraft/resources/Identifier;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, next));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(next);
            il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            il.add(new IincInsnNode(2, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, loop));
            il.add(tryE);
            il.add(catchH);
            il.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new InsnNode(Opcodes.POP));
            il.add(retFalse);
            il.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(hasFp);
        }

        // public static boolean oalgo$shouldSkipNativeHand()Z
        MethodNode skip = new MethodNode(SYN_PUB_STAT, "oalgo$shouldSkipNativeHand", "()Z", null, null);
        {
            LabelNode checkIrisMh = new LabelNode(), retTrue = new LabelNode();
            InsnList il = skip.instructions;
            // 1. Existing IrisCompat check
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "foundry/veil/api/compat/IrisCompat", "INSTANCE", "Lfoundry/veil/api/compat/IrisCompat;"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, checkIrisMh));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "foundry/veil/api/compat/IrisCompat", "INSTANCE", "Lfoundry/veil/api/compat/IrisCompat;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "foundry/veil/api/compat/IrisCompat", "areShadersLoaded", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, retTrue));
            // 2. MethodHandle check to IrisApi.getInstance().isShaderPackInUse()
            il.add(checkIrisMh);
            il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$isIrisShaderPackInUse", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, retTrue));
            // 3. Skip when no Veil core/first_person post-processing pipeline is active
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$hasActiveFirstPersonPipeline", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, retTrue));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(retTrue);
            il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(skip);
        }
        addMarker(cn, "oalgo$vfpOptV2");
    }

    private static void patchVeilPipelineGameRendererMixin(ClassNode cn) {
        MethodNode mn = findMethod(cn, "veil$renderNativeHand", "(Lnet/minecraft/client/renderer/state/level/CameraRenderState;Lnet/minecraft/client/renderer/state/level/PlayerRenderState;Lcom/mojang/renderpearl/api/textures/GpuTextureView;Lcom/llamalad7/mixinextras/injector/wrapoperation/Operation;)V");
        // Idempotency: already calls oalgo$shouldSkipNativeHand
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("oalgo$shouldSkipNativeHand")) return;
        }
        int hits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                    && fi.owner.equals("foundry/veil/api/compat/IrisCompat")
                    && fi.name.equals("INSTANCE")) {
                AbstractInsnNode j1 = nextReal(fi.getNext());
                AbstractInsnNode f2 = j1 != null ? nextReal(j1.getNext()) : null;
                AbstractInsnNode m2 = f2 != null ? nextReal(f2.getNext()) : null;
                AbstractInsnNode j2 = m2 != null ? nextReal(m2.getNext()) : null;
                if (j1 instanceof JumpInsnNode jn1 && jn1.getOpcode() == Opcodes.IFNULL
                        && f2 instanceof FieldInsnNode fi2 && fi2.getOpcode() == Opcodes.GETSTATIC
                        && fi2.owner.equals("foundry/veil/api/compat/IrisCompat")
                        && m2 instanceof MethodInsnNode mi2 && mi2.name.equals("areShadersLoaded")
                        && j2 instanceof JumpInsnNode jn2 && jn2.getOpcode() == Opcodes.IFEQ) {
                    LabelNode skipToNative = jn2.label;
                    InsnList rep = new InsnList();
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "foundry/veil/impl/client/render/pipeline/VeilFirstPersonRenderer", "oalgo$shouldSkipNativeHand", "()Z", false));
                    rep.add(new JumpInsnNode(Opcodes.IFEQ, skipToNative));
                    mn.instructions.insertBefore(fi, rep);
                    removeRange(mn.instructions, fi, jn2);
                    hits++;
                    break;
                }
            }
        }
        if (hits != 1) {
            throw new IllegalStateException("PipelineGameRendererMixin.veil$renderNativeHand IrisCompat hits=" + hits);
        }
    }

    private static int replaceNewZeroVec4(MethodNode mn, String zeroOwner) {
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("org/joml/Vector4f")) {
                AbstractInsnNode dup = nextReal(ti.getNext());
                AbstractInsnNode f0 = nextReal(dup.getNext());
                AbstractInsnNode init = nextReal(f0.getNext());
                if (dup != null && dup.getOpcode() == Opcodes.DUP
                        && f0 != null && f0.getOpcode() == Opcodes.FCONST_0
                        && init instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESPECIAL
                        && mi.owner.equals("org/joml/Vector4f")
                        && mi.name.equals("<init>")
                        && mi.desc.equals("(F)V")) {
                    nxt = init.getNext();
                    mn.instructions.insertBefore(ti, new FieldInsnNode(Opcodes.GETSTATIC, zeroOwner, "oalgo$ZERO", "Lorg/joml/Vector4f;"));
                    removeRange(mn.instructions, ti, init);
                    count++;
                }
            }
            n = nxt;
        }
        return count;
    }

    // ------------------------------------------------------------------ 2. ETF-EMF-SUITE
    private static void patchEtfManager(ClassNode cn) {
        if (hasField(cn, "oalgo$etfOptV1")) return;
        cn.fields.add(new FieldNode(SYN_PRIV_STAT, "oalgo$lastResetNanos", "J", null, null));
        cn.fields.add(new FieldNode(SYN_PRIV_STAT, "oalgo$lastPackOrder", "Ljava/util/List;", null, null));
        cn.fields.add(new FieldNode(SYN_PRIV_STAT, "oalgo$lastLoggedSuffixes", "Ljava/lang/String;", null, null));

        // 2a. Rename resetInstance()V -> oalgo$resetInstanceImpl()V and wrap with 500ms unchanged-pack coalescer
        MethodNode origReset = findMethod(cn, "resetInstance", "()V");
        origReset.name = "oalgo$resetInstanceImpl";
        origReset.access = (origReset.access & ~Opcodes.ACC_PUBLIC) | Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;

        // Helper: oalgo$currentPackIds() -> List<String> (zero stream!)
        MethodNode getPacks = new MethodNode(SYN_PRIV_STAT, "oalgo$currentPackIds", "()Ljava/util/List;", null, null);
        {
            LabelNode tryStart = new LabelNode(), tryEnd = new LabelNode(), catchLbl = new LabelNode();
            LabelNode loopStart = new LabelNode(), loopEnd = new LabelNode();
            getPacks.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchLbl, "java/lang/Throwable"));
            InsnList il = getPacks.instructions;
            il.add(tryStart);
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/Minecraft", "getResourceManager", "()Lnet/minecraft/server/packs/resources/ResourceManager;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/server/packs/resources/ResourceManager", "listPacks", "()Ljava/util/stream/Stream;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 160));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(loopStart);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/util/Iterator", "java/util/ArrayList"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, loopEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/packs/PackResources"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/server/packs/PackResources", "packId", "()Ljava/lang/String;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, loopStart));
            il.add(loopEnd);
            il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(tryEnd);
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(catchLbl);
            il.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(getPacks);
        }

        // Wrapper public static synchronized void resetInstance()V
        MethodNode wrap = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED, "resetInstance", "()V", null, null);
        {
            LabelNode doReset = new LabelNode();
            InsnList il = wrap.instructions;
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/System", "nanoTime", "()J", false));
            il.add(new VarInsnNode(Opcodes.LSTORE, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$currentPackIds", "()Ljava/util/List;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            // if (lastResetNanos != 0 && now - lastResetNanos < 500_000_000L && packs != null && packs.equals(lastPackOrder)) return;
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$lastResetNanos", "J"));
            il.add(new InsnNode(Opcodes.LCONST_0));
            il.add(new InsnNode(Opcodes.LCMP));
            il.add(new JumpInsnNode(Opcodes.IFEQ, doReset));
            il.add(new VarInsnNode(Opcodes.LLOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$lastResetNanos", "J"));
            il.add(new InsnNode(Opcodes.LSUB));
            il.add(new LdcInsnNode(500_000_000L));
            il.add(new InsnNode(Opcodes.LCMP));
            il.add(new JumpInsnNode(Opcodes.IFGE, doReset));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, doReset));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$lastPackOrder", "Ljava/util/List;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "equals", "(Ljava/lang/Object;)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, doReset));
            il.add(new InsnNode(Opcodes.RETURN));
            il.add(doReset);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{Opcodes.LONG, "java/util/List"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.LLOAD, 0));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$lastResetNanos", "J"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$lastPackOrder", "Ljava/util/List;"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "traben/entity_texture_features/features/property_reading/properties/optifine_properties/BlocksProperty", "oalgo$clearStateCache", "()V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$resetInstanceImpl", "()V", false));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(wrap);
        }

        // 2b. public static synchronized void oalgo$clearPerWorldCaches()V (for disconnect: no disk reload, no pack scan!)
        MethodNode clrWorld = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED, "oalgo$clearPerWorldCaches", "()V", null, null);
        {
            LabelNode done = new LabelNode();
            InsnList il = clrWorld.instructions;
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "traben/entity_texture_features/features/state/ETFState", "clear", "()V", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "instance", "Ltraben/entity_texture_features/features/ETFManager;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "LAST_SUFFIX_OF_ENTITY", "Ltraben/entity_texture_features/utils/ETFLruCache$UUIDInteger;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "traben/entity_texture_features/utils/ETFLruCache$UUIDInteger", "clear", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "LAST_RULE_INDEX_OF_ENTITY", "Ltraben/entity_texture_features/utils/ETFLruCache$UUIDInteger;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "traben/entity_texture_features/utils/ETFLruCache$UUIDInteger", "clear", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "ENTITY_DEBUG", "Ljava/util/UUID;"));
            il.add(done);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{cn.name}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(clrWorld);
        }

        // 2c. Deduplicate "emissive suffixes loaded: ..." log in <init>
        MethodNode logDedup = new MethodNode(SYN_PRIV_STAT, "oalgo$logEmissiveOnce", "(Ljava/lang/String;)V", null, null);
        {
            LabelNode skip = new LabelNode();
            InsnList il = logDedup.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$lastLoggedSuffixes", "Ljava/lang/String;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, skip));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$lastLoggedSuffixes", "Ljava/lang/String;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "traben/entity_texture_features/utils/ETFUtils2", "logMessage", "(Ljava/lang/String;)V", false));
            il.add(skip);
            il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(logDedup);
        }
        MethodNode ctor = findMethod(cn, "<init>", "()V");
        int logSites = 0;
        for (AbstractInsnNode n = ctor.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals("traben/entity_texture_features/utils/ETFUtils2")
                    && mi.name.equals("logMessage")
                    && mi.desc.equals("(Ljava/lang/String;)V")) {
                AbstractInsnNode prev = prevReal(mi.getPrevious());
                if (prev instanceof InvokeDynamicInsnNode idi && idi.name.equals("makeConcatWithConstants")) {
                    mi.owner = cn.name;
                    mi.name = "oalgo$logEmissiveOnce";
                    logSites++;
                }
            }
        }
        if (logSites != 1) {
            throw new IllegalStateException("ETFManager.<init> emissive logMessage sites=" + logSites);
        }
        addMarker(cn, "oalgo$etfOptV1");
    }

    private static void patchEtfMixinMc(ClassNode cn) {
        MethodNode mn = findMethod(cn, "etf$injected", "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("oalgo$clearPerWorldCaches")) return;
        }
        int hits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals("traben/entity_texture_features/features/ETFManager")
                    && mi.name.equals("resetInstance")
                    && mi.desc.equals("()V")) {
                mi.name = "oalgo$clearPerWorldCaches";
                hits++;
            }
        }
        if (hits != 1) throw new IllegalStateException("MixinMinecraftClient.etf$injected resetInstance hits=" + hits);
    }

    private static void patchEtfBlocksProperty(ClassNode cn) {
        if (hasField(cn, "oalgo$blocksOptV1")) return;
        cn.fields.add(new FieldNode(SYN_PRIV_STAT_FIN, "oalgo$STATE_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;", null, null));
        MethodNode clinit = ensureClinit(cn);
        InsnList initCache = new InsnList();
        initCache.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ConcurrentHashMap"));
        initCache.add(new InsnNode(Opcodes.DUP));
        initCache.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        initCache.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "(I)V", false));
        initCache.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$STATE_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
        prependInsn(clinit, initCache);

        // public static void oalgo$clearStateCache()V
        MethodNode clearM = new MethodNode(SYN_PUB_STAT, "oalgo$clearStateCache", "()V", null, null);
        clearM.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$STATE_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
        clearM.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "clear", "()V", false));
        clearM.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(clearM);

        // Zero-stream helper: oalgo$buildStateSuffix(BlockState) -> String ("" if no properties, else ":k=v:...")
        MethodNode buildM = new MethodNode(SYN_PRIV_STAT, "oalgo$buildStateSuffix", "(Lnet/minecraft/world/level/block/state/BlockState;)Ljava/lang/String;", null, null);
        {
            LabelNode loopStart = new LabelNode(), loopEnd = new LabelNode(), notNullVal = new LabelNode();
            LabelNode afterSep = new LabelNode(), afterVal = new LabelNode(), notBig = new LabelNode();
            InsnList il = buildM.instructions;
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$STATE_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            LabelNode miss = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, miss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(miss);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"net/minecraft/world/level/block/state/BlockState", "java/lang/String"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "getValues", "()Ljava/util/stream/Stream;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            LabelNode hasAny = new LabelNode();
            il.add(new JumpInsnNode(Opcodes.IFNE, hasAny));
            il.add(new LdcInsnNode(""));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            LabelNode storeCache = new LabelNode();
            il.add(new JumpInsnNode(Opcodes.GOTO, storeCache));
            il.add(hasAny);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"net/minecraft/world/level/block/state/BlockState", "java/lang/String", "java/util/Iterator"}, 0, new Object[]{}));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 48));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(loopStart);
            il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{"net/minecraft/world/level/block/state/BlockState", "java/lang/String", "java/util/Iterator", "java/lang/StringBuilder"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, loopEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/state/properties/Property$Value"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new IntInsnNode(Opcodes.BIPUSH, ':'));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(C)Ljava/lang/StringBuilder;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(afterSep);
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, notNullVal));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new LdcInsnNode("<NULL>"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, afterVal));
            il.add(notNullVal);
            il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{"net/minecraft/world/level/block/state/BlockState", "java/lang/String", "java/util/Iterator", "java/lang/StringBuilder", "net/minecraft/world/level/block/state/properties/Property$Value"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/properties/Property$Value", "property", "()Lnet/minecraft/world/level/block/state/properties/Property;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/properties/Property", "getName", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new IntInsnNode(Opcodes.BIPUSH, '='));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(C)Ljava/lang/StringBuilder;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/properties/Property$Value", "valueName", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(afterVal);
            il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{"net/minecraft/world/level/block/state/BlockState", "java/lang/String", "java/util/Iterator", "java/lang/StringBuilder"}, 0, new Object[]{}));
            il.add(new JumpInsnNode(Opcodes.GOTO, loopStart));
            il.add(loopEnd);
            il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{"net/minecraft/world/level/block/state/BlockState", "java/lang/String", "java/util/Iterator", "java/lang/StringBuilder"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(storeCache);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"net/minecraft/world/level/block/state/BlockState", "java/lang/String", "java/util/Iterator"}, 0, new Object[]{}));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$STATE_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "size", "()I", false));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 8192));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, notBig));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$STATE_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "clear", "()V", false));
            il.add(notBig);
            il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$STATE_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(buildM);
        }

        // Replace body of getFromStateBlockNameWithStateData (preserving doPrint check!)
        MethodNode target = findMethod(cn, "getFromStateBlockNameWithStateData", "(Lnet/minecraft/world/level/block/state/BlockState;)Ljava/lang/String;");
        target.instructions.clear();
        target.tryCatchBlocks.clear();
        target.localVariables = null;
        {
            LabelNode noSuffix = new LabelNode(), noPrint = new LabelNode();
            InsnList il = target.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getFromStateBlockNameOnly", "(Lnet/minecraft/world/level/block/state/BlockState;)Ljava/lang/String;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$buildStateSuffix", "(Lnet/minecraft/world/level/block/state/BlockState;)Ljava/lang/String;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, noSuffix));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "concat", "(Ljava/lang/String;)Ljava/lang/String;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(noSuffix);
            il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{cn.name, "net/minecraft/world/level/block/state/BlockState", "java/lang/String", "java/lang/String"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "doPrint", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, noPrint));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new LdcInsnNode("[ETF]: block state name: "));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(Ljava/lang/String;)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "traben/entity_texture_features/utils/ETFUtils2", "logMessage", "(Ljava/lang/String;)V", false));
            il.add(noPrint);
            il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        addMarker(cn, "oalgo$blocksOptV1");
    }

    private static void patchEtfItemProperty(ClassNode cn) {
        if (hasField(cn, "oalgo$itemOptV1")) return;
        MethodNode helper = new MethodNode(SYN_PRIV_STAT, "oalgo$isSingleSpecial", "(Ljava/util/Set;)Z", null, null);
        {
            LabelNode retTrue = new LabelNode(), retFalse = new LabelNode();
            InsnList il = helper.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            for (String s : new String[]{"none", "any", "holding", "wearing"}) {
                il.add(new LdcInsnNode(s));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
                il.add(new JumpInsnNode(Opcodes.IFNE, retTrue));
            }
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(retTrue);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/util/Set", "java/lang/Object"}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(helper);
        }
        MethodNode mn = findMethod(cn, "testEntityInternal", "(Ltraben/entity_texture_features/features/state/ETFEntityRenderState;)Z");
        int hits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && mi.owner.equals("java/util/Set")
                    && mi.name.equals("stream")
                    && mi.desc.equals("()Ljava/util/stream/Stream;")) {
                AbstractInsnNode indy = nextReal(mi.getNext());
                AbstractInsnNode anyM = nextReal(indy.getNext());
                if (indy instanceof InvokeDynamicInsnNode
                        && anyM instanceof MethodInsnNode am
                        && am.name.equals("anyMatch")) {
                    mn.instructions.insertBefore(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$isSingleSpecial", "(Ljava/util/Set;)Z", false));
                    removeRange(mn.instructions, mi, anyM);
                    hits++;
                    break;
                }
            }
        }
        if (hits != 1) throw new IllegalStateException("ItemProperty.testEntityInternal stream hits=" + hits);
        addMarker(cn, "oalgo$itemOptV1");
    }

    // ------------------------------------------------------------------ 2b. ETF SHADOW SKIP + ZERO-LAMBDA BUFFER INIT (WAVE 2)
    private static void patchEtfState(ClassNode cn) {
        if (hasField(cn, "oalgo$etfStateOptV2")) return;
        cn.fields.add(new FieldNode(SYN_PRIV_STAT | Opcodes.ACC_VOLATILE, "oalgo$shadowProbed", "Z", null, null));
        cn.fields.add(new FieldNode(SYN_PRIV_STAT, "oalgo$shadowActive", "Ljava/lang/invoke/MethodHandle;", null, null));

        MethodNode probe = new MethodNode(SYN_PRIV_STAT, "oalgo$probeShadow", "()V", null, null);
        {
            LabelNode tryS = new LabelNode(), tryE = new LabelNode(), catchH = new LabelNode(), done = new LabelNode();
            probe.tryCatchBlocks.add(new TryCatchBlockNode(tryS, tryE, catchH, "java/lang/Throwable"));
            InsnList il = probe.instructions;
            il.add(tryS);
            il.add(new LdcInsnNode("net.irisshaders.iris.shadows.ShadowRenderingState"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
            il.add(new LdcInsnNode("areShadowsCurrentlyBeingRendered"));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/invoke/MethodHandles", "publicLookup", "()Ljava/lang/invoke/MethodHandles$Lookup;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/invoke/MethodHandles$Lookup", "unreflect", "(Ljava/lang/reflect/Method;)Ljava/lang/invoke/MethodHandle;", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "TYPE", "Ljava/lang/Class;"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/invoke/MethodType", "methodType", "(Ljava/lang/Class;)Ljava/lang/invoke/MethodType;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/invoke/MethodHandle", "asType", "(Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/MethodHandle;", false));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$shadowActive", "Ljava/lang/invoke/MethodHandle;"));
            il.add(tryE);
            il.add(new JumpInsnNode(Opcodes.GOTO, done));
            il.add(catchH);
            il.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$shadowActive", "Ljava/lang/invoke/MethodHandle;"));
            il.add(done);
            il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$shadowProbed", "Z"));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(probe);
        }

        MethodNode isSh = new MethodNode(SYN_PRIV_STAT, "oalgo$isShadowPass", "()Z", null, null);
        {
            LabelNode probed = new LabelNode(), tryS = new LabelNode(), tryE = new LabelNode(), catchH = new LabelNode(), retFalse = new LabelNode();
            isSh.tryCatchBlocks.add(new TryCatchBlockNode(tryS, tryE, catchH, "java/lang/Throwable"));
            InsnList il = isSh.instructions;
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$shadowProbed", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFNE, probed));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$probeShadow", "()V", false));
            il.add(probed);
            il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$shadowActive", "Ljava/lang/invoke/MethodHandle;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
            il.add(tryS);
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/invoke/MethodHandle", "invokeExact", "()Z", false));
            il.add(tryE);
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(catchH);
            il.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new InsnNode(Opcodes.POP));
            il.add(retFalse);
            il.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(isSh);
        }

        MethodNode ins = findMethod(cn, "insertETFDataIntoVertexConsumer", "(Ltraben/entity_texture_features/utils/URenderTypeToVertexConsumer;Lnet/minecraft/client/renderer/rendertype/RenderType;Lcom/mojang/blaze3d/vertex/VertexConsumer;)V");
        ins.instructions.clear();
        ins.tryCatchBlocks.clear();
        ins.localVariables = null;
        {
            LabelNode ret = new LabelNode(), doInit = new LabelNode();
            InsnList il = ins.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "traben/entity_texture_features/utils/ETFVertexConsumer"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, ret));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$isShadowPass", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, ret));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, doInit));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, ret));
            il.add(doInit);
            il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "traben/entity_texture_features/utils/ETFVertexConsumer"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "traben/entity_texture_features/utils/ETFVertexConsumer", "etf$initETFVertexConsumer", "(Ltraben/entity_texture_features/utils/URenderTypeToVertexConsumer;Lnet/minecraft/client/renderer/rendertype/RenderType;)V", true));
            il.add(ret);
            il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            il.add(new InsnNode(Opcodes.RETURN));
        }
        addMarker(cn, "oalgo$etfStateOptV2");
    }

    private static void patchEtfMixinBufferBuilder(ClassNode cn) {
        MethodNode mn = findMethod(cn, "etf$initETFVertexConsumer", "(Ltraben/entity_texture_features/utils/URenderTypeToVertexConsumer;Lnet/minecraft/client/renderer/rendertype/RenderType;)V");
        // Idempotency: already replaced Optional.ifPresent with isPresent
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Optional") && mi.name.equals("isPresent")) return;
        }
        int hits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Optional") && mi.name.equals("ifPresent")) {
                AbstractInsnNode indy = prevReal(mi.getPrevious());
                AbstractInsnNode al0 = indy != null ? prevReal(indy.getPrevious()) : null;
                AbstractInsnNode al4 = al0 != null ? prevReal(al0.getPrevious()) : null;
                AbstractInsnNode retInsn = nextReal(mi.getNext());
                if (indy instanceof InvokeDynamicInsnNode
                        && al0 instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0
                        && al4 instanceof VarInsnNode v4 && v4.getOpcode() == Opcodes.ALOAD
                        && retInsn != null && retInsn.getOpcode() == Opcodes.RETURN) {
                    int optVar = v4.var;
                    // Reuse existing LabelNode before RETURN to avoid emitting consecutive FrameNodes!
                    LabelNode skip = null;
                    for (AbstractInsnNode p = retInsn.getPrevious(); p != null && p.getOpcode() < 0; p = p.getPrevious()) {
                        if (p instanceof LabelNode ln) {
                            skip = ln;
                            break;
                        }
                    }
                    InsnList rep = new InsnList();
                    LabelNode targetSkip = skip != null ? skip : new LabelNode();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, optVar));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
                    rep.add(new JumpInsnNode(Opcodes.IFEQ, targetSkip));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "traben/entity_texture_features/features/ETFManager", "getInstance", "()Ltraben/entity_texture_features/features/ETFManager;", false));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, optVar));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
                    rep.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/resources/Identifier"));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "traben/entity_texture_features/features/ETFManager", "parseETFTexture", "(Lnet/minecraft/resources/Identifier;)Ltraben/entity_texture_features/features/texture_handlers/ETFTexture;", false));
                    rep.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "etf$ETFTexture", "Ltraben/entity_texture_features/features/texture_handlers/ETFTexture;"));
                    if (skip == null) {
                        rep.add(targetSkip);
                        rep.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                    }
                    mn.instructions.insertBefore(al4, rep);
                    removeRange(mn.instructions, al4, mi);
                    hits++;
                    break;
                }
            }
        }
        if (hits != 1) {
            throw new IllegalStateException("MixinBufferBuilder.etf$initETFVertexConsumer ifPresent hits=" + hits);
        }
    }

    // ------------------------------------------------------------------ 3. GECKOLIB
    private static void patchGeckoAnimationProcessor(ClassNode cn) {
        if (hasField(cn, "oalgo$geckoOptV1")) return;
        cn.fields.add(new FieldNode(SYN_PRIV_STAT_FIN, "oalgo$EMPTY_STATES", "[Lcom/geckolib/animation/state/ControllerState;", null, null));
        cn.fields.add(new FieldNode(SYN_PRIV_STAT_FIN, "oalgo$TRANSITION_SET", "Ljava/lang/ThreadLocal;", null, null));

        MethodNode clinit = ensureClinit(cn);
        InsnList init = new InsnList();
        init.add(new InsnNode(Opcodes.ICONST_0));
        init.add(new TypeInsnNode(Opcodes.ANEWARRAY, "com/geckolib/animation/state/ControllerState"));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$EMPTY_STATES", "[Lcom/geckolib/animation/state/ControllerState;"));
        init.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ThreadLocal"));
        init.add(new InsnNode(Opcodes.DUP));
        init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$TRANSITION_SET", "Ljava/lang/ThreadLocal;"));
        prependInsn(clinit, init);

        // Helper: borrow cleared ThreadLocal<ObjectOpenHashSet>
        MethodNode borrowSet = new MethodNode(SYN_PRIV_STAT, "oalgo$borrowTransitionSet", "(I)Lit/unimi/dsi/fastutil/objects/ObjectOpenHashSet;", null, null);
        {
            LabelNode miss = new LabelNode();
            InsnList il = borrowSet.instructions;
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$TRANSITION_SET", "Ljava/lang/ThreadLocal;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "it/unimi/dsi/fastutil/objects/ObjectOpenHashSet"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, miss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "it/unimi/dsi/fastutil/objects/ObjectOpenHashSet", "clear", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(miss);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{Opcodes.INTEGER, "it/unimi/dsi/fastutil/objects/ObjectOpenHashSet"}, 0, new Object[]{}));
            il.add(new TypeInsnNode(Opcodes.NEW, "it/unimi/dsi/fastutil/objects/ObjectOpenHashSet"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ILOAD, 0));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 16));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "it/unimi/dsi/fastutil/objects/ObjectOpenHashSet", "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$TRANSITION_SET", "Ljava/lang/ThreadLocal;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(borrowSet);
        }

        // Replace new ObjectOpenHashSet(boneAnimations.length) in createBoneSnapshots
        MethodNode cbs = findMethod(cn, "createBoneSnapshots", "(Lcom/geckolib/animation/state/ControllerState;Lcom/geckolib/renderer/base/BoneSnapshots;)V");
        int setHits = 0;
        for (AbstractInsnNode n = cbs.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("it/unimi/dsi/fastutil/objects/ObjectOpenHashSet")) {
                AbstractInsnNode dup = nextReal(ti.getNext());
                AbstractInsnNode al6 = nextReal(dup.getNext());
                AbstractInsnNode alen = nextReal(al6.getNext());
                AbstractInsnNode initM = nextReal(alen.getNext());
                if (dup.getOpcode() == Opcodes.DUP
                        && al6 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD
                        && alen.getOpcode() == Opcodes.ARRAYLENGTH
                        && initM instanceof MethodInsnNode mi && mi.name.equals("<init>") && mi.desc.equals("(I)V")) {
                    nxt = initM.getNext();
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, vi.var));
                    rep.add(new InsnNode(Opcodes.ARRAYLENGTH));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$borrowTransitionSet", "(I)Lit/unimi/dsi/fastutil/objects/ObjectOpenHashSet;", false));
                    cbs.instructions.insertBefore(ti, rep);
                    removeRange(cbs.instructions, ti, initM);
                    setHits++;
                }
            }
            n = nxt;
        }
        if (setHits != 1) throw new IllegalStateException("createBoneSnapshots ObjectOpenHashSet hits=" + setHits);

        // Wrap extractControllerStates to skip ObjectArrayList(0) & ControllerState[0] alloc when controllers empty
        MethodNode ecs = findMethod(cn, "extractControllerStates", "(Lcom/geckolib/animatable/GeoAnimatable;Lcom/geckolib/renderer/base/GeoRenderState;Lcom/geckolib/model/GeoModel;)V");
        ecs.name = "oalgo$extractControllerStatesImpl";
        ecs.access = (ecs.access & ~Opcodes.ACC_PUBLIC) | Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;
        MethodNode ecsWrap = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "extractControllerStates", ecs.desc, ecs.signature, null);
        {
            LabelNode notEmpty = new LabelNode();
            InsnList il = ecsWrap.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/geckolib/constant/DataTickets", "ANIMATABLE_MANAGER", "Lcom/geckolib/constant/dataticket/DataTicket;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/geckolib/renderer/base/GeoRenderState", "getGeckolibData", "(Lcom/geckolib/constant/dataticket/DataTicket;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/geckolib/animatable/manager/AnimatableManager"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "requireNonNull", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/geckolib/animatable/manager/AnimatableManager"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/geckolib/animatable/manager/AnimatableManager", "getAnimationControllers", "()Ljava/util/Map;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, notEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/geckolib/renderer/base/GeoRenderState", "getAnimatableAge", "()D", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/geckolib/animatable/manager/AnimatableManager", "markRenderedAt", "(D)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/geckolib/constant/DataTickets", "ANIMATION_CONTROLLER_STATES", "Lcom/geckolib/constant/dataticket/DataTicket;"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$EMPTY_STATES", "[Lcom/geckolib/animation/state/ControllerState;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/geckolib/renderer/base/GeoRenderState", "addGeckolibData", "(Lcom/geckolib/constant/dataticket/DataTicket;Ljava/lang/Object;)V", true));
            il.add(new InsnNode(Opcodes.RETURN));
            il.add(notEmpty);
            il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{"com/geckolib/animatable/GeoAnimatable", "com/geckolib/renderer/base/GeoRenderState", "com/geckolib/model/GeoModel", "com/geckolib/animatable/manager/AnimatableManager"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$extractControllerStatesImpl", ecs.desc, false));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(ecsWrap);
        }
        addMarker(cn, "oalgo$geckoOptV1");
    }

    // ------------------------------------------------------------------ 4. SKYAESTHETICS
    private static void addTransformScratchHelpers(ClassNode cn) {
        cn.fields.add(new FieldNode(SYN_PRIV_STAT_FIN, "oalgo$V4", "Lorg/joml/Vector4f;", null, null));
        cn.fields.add(new FieldNode(SYN_PRIV_STAT_FIN, "oalgo$V3", "Lorg/joml/Vector3f;", null, null));
        cn.fields.add(new FieldNode(SYN_PRIV_STAT_FIN, "oalgo$M4", "Lorg/joml/Matrix4f;", null, null));
        MethodNode clinit = ensureClinit(cn);
        InsnList init = new InsnList();
        init.add(new TypeInsnNode(Opcodes.NEW, "org/joml/Vector4f"));
        init.add(new InsnNode(Opcodes.DUP));
        init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "org/joml/Vector4f", "<init>", "()V", false));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$V4", "Lorg/joml/Vector4f;"));
        init.add(new TypeInsnNode(Opcodes.NEW, "org/joml/Vector3f"));
        init.add(new InsnNode(Opcodes.DUP));
        init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "org/joml/Vector3f", "<init>", "()V", false));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$V3", "Lorg/joml/Vector3f;"));
        init.add(new TypeInsnNode(Opcodes.NEW, "org/joml/Matrix4f"));
        init.add(new InsnNode(Opcodes.DUP));
        init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "org/joml/Matrix4f", "<init>", "()V", false));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$M4", "Lorg/joml/Matrix4f;"));
        prependInsn(clinit, init);

        MethodNode pv4 = new MethodNode(SYN_PRIV_STAT, "oalgo$packV4", "(FFFF)Lorg/joml/Vector4f;", null, null);
        pv4.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$V4", "Lorg/joml/Vector4f;"));
        pv4.instructions.add(new VarInsnNode(Opcodes.FLOAD, 0));
        pv4.instructions.add(new VarInsnNode(Opcodes.FLOAD, 1));
        pv4.instructions.add(new VarInsnNode(Opcodes.FLOAD, 2));
        pv4.instructions.add(new VarInsnNode(Opcodes.FLOAD, 3));
        pv4.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Vector4f", "set", "(FFFF)Lorg/joml/Vector4f;", false));
        pv4.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(pv4);

        MethodNode zv3 = new MethodNode(SYN_PRIV_STAT, "oalgo$zeroV3", "()Lorg/joml/Vector3f;", null, null);
        zv3.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$V3", "Lorg/joml/Vector3f;"));
        zv3.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Vector3f", "zero", "()Lorg/joml/Vector3f;", false));
        zv3.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(zv3);

        MethodNode im4 = new MethodNode(SYN_PRIV_STAT, "oalgo$idM4", "()Lorg/joml/Matrix4f;", null, null);
        im4.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$M4", "Lorg/joml/Matrix4f;"));
        im4.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Matrix4f", "identity", "()Lorg/joml/Matrix4f;", false));
        im4.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(im4);
    }

    private static int rewriteWriteTransformAllocs(ClassNode cn, MethodNode mn) {
        int hits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals("fr/tathan/sky_aesthetics/Compat264")
                    && mi.name.equals("writeTransformCopy")) {
                // Walk backwards to rewrite:
                //   NEW Matrix4f; DUP; INVOKESPECIAL <init>()V -> INVOKESTATIC oalgo$idM4()
                //   NEW Vector3f; DUP; INVOKESPECIAL <init>()V -> INVOKESTATIC oalgo$zeroV3()
                //   NEW Vector4f; DUP; <4 floats>; INVOKESPECIAL <init>(FFFF)V -> INVOKESTATIC oalgo$packV4(FFFF)
                AbstractInsnNode mInit = prevReal(mi.getPrevious());
                if (mInit instanceof MethodInsnNode mmi && mmi.owner.equals("org/joml/Matrix4f") && mmi.name.equals("<init>") && mmi.desc.equals("()V")) {
                    AbstractInsnNode mDup = prevReal(mmi.getPrevious());
                    AbstractInsnNode mNew = prevReal(mDup.getPrevious());
                    if (mDup.getOpcode() == Opcodes.DUP && mNew instanceof TypeInsnNode && mNew.getOpcode() == Opcodes.NEW) {
                        AbstractInsnNode vInit = prevReal(mNew.getPrevious());
                        if (vInit instanceof MethodInsnNode vmi && vmi.owner.equals("org/joml/Vector3f") && vmi.name.equals("<init>") && vmi.desc.equals("()V")) {
                            AbstractInsnNode vDup = prevReal(vmi.getPrevious());
                            AbstractInsnNode vNew = prevReal(vDup.getPrevious());
                            if (vDup.getOpcode() == Opcodes.DUP && vNew instanceof TypeInsnNode && vNew.getOpcode() == Opcodes.NEW) {
                                // Find matching NEW Vector4f + DUP before vNew
                                AbstractInsnNode scan = prevReal(vNew.getPrevious());
                                if (scan instanceof MethodInsnNode v4mi && v4mi.owner.equals("org/joml/Vector4f") && v4mi.name.equals("<init>") && v4mi.desc.equals("(FFFF)V")) {
                                    AbstractInsnNode v4New = null;
                                    for (AbstractInsnNode back = v4mi.getPrevious(); back != null; back = back.getPrevious()) {
                                        if (back instanceof TypeInsnNode t4 && t4.getOpcode() == Opcodes.NEW && t4.desc.equals("org/joml/Vector4f")) {
                                            AbstractInsnNode d4 = nextReal(t4.getNext());
                                            if (d4 != null && d4.getOpcode() == Opcodes.DUP) {
                                                v4New = t4;
                                                break;
                                            }
                                        }
                                    }
                                    if (v4New != null) {
                                        AbstractInsnNode d4 = nextReal(v4New.getNext());
                                        mn.instructions.set(v4mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$packV4", "(FFFF)Lorg/joml/Vector4f;", false));
                                        mn.instructions.remove(d4);
                                        mn.instructions.remove(v4New);
                                        mn.instructions.insertBefore(vNew, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$zeroV3", "()Lorg/joml/Vector3f;", false));
                                        removeRange(mn.instructions, vNew, vmi);
                                        mn.instructions.insertBefore(mNew, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$idM4", "()Lorg/joml/Matrix4f;", false));
                                        removeRange(mn.instructions, mNew, mmi);
                                        hits++;
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
        return hits;
    }

    private static void patchSkyDimensionRenderer(ClassNode cn) {
        if (hasField(cn, "oalgo$skyOptV1")) return;
        addTransformScratchHelpers(cn);
        cn.fields.add(new FieldNode(SYN_PRIV_STAT_FIN, "oalgo$POSE", "Lcom/mojang/blaze3d/vertex/PoseStack;", null, null));
        cn.fields.add(new FieldNode(SYN_PRIV_STAT_FIN, "oalgo$TEMP_BUFS", "Ljava/util/ArrayList;", null, null));
        cn.fields.add(new FieldNode(SYN_PRIV_STAT_FIN, "oalgo$QUATS", "[Lorg/joml/Quaternionf;", null, null));
        cn.fields.add(new FieldNode(SYN_PRIV_STAT_FIN, "oalgo$STAR_V3", "[Lorg/joml/Vector3f;", null, null));

        MethodNode clinit = ensureClinit(cn);
        InsnList init = new InsnList();
        init.add(new TypeInsnNode(Opcodes.NEW, "com/mojang/blaze3d/vertex/PoseStack"));
        init.add(new InsnNode(Opcodes.DUP));
        init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/mojang/blaze3d/vertex/PoseStack", "<init>", "()V", false));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$POSE", "Lcom/mojang/blaze3d/vertex/PoseStack;"));
        init.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        init.add(new InsnNode(Opcodes.DUP));
        init.add(new InsnNode(Opcodes.ICONST_4));
        init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$TEMP_BUFS", "Ljava/util/ArrayList;"));
        // 3 Quaternionf slots (XP, YP, ZP)
        init.add(new InsnNode(Opcodes.ICONST_3));
        init.add(new TypeInsnNode(Opcodes.ANEWARRAY, "org/joml/Quaternionf"));
        for (int i = 0; i < 3; i++) {
            init.add(new InsnNode(Opcodes.DUP));
            init.add(new InsnNode(Opcodes.ICONST_0 + i));
            init.add(new TypeInsnNode(Opcodes.NEW, "org/joml/Quaternionf"));
            init.add(new InsnNode(Opcodes.DUP));
            init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "org/joml/Quaternionf", "<init>", "()V", false));
            init.add(new InsnNode(Opcodes.AASTORE));
        }
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$QUATS", "[Lorg/joml/Quaternionf;"));
        // 16 Vector3f slots for renderOneShootingStar (no aliasing across live locals)
        init.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        init.add(new TypeInsnNode(Opcodes.ANEWARRAY, "org/joml/Vector3f"));
        for (int i = 0; i < 16; i++) {
            init.add(new InsnNode(Opcodes.DUP));
            init.add(new IntInsnNode(Opcodes.BIPUSH, i));
            init.add(new TypeInsnNode(Opcodes.NEW, "org/joml/Vector3f"));
            init.add(new InsnNode(Opcodes.DUP));
            init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "org/joml/Vector3f", "<init>", "()V", false));
            init.add(new InsnNode(Opcodes.AASTORE));
        }
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$STAR_V3", "[Lorg/joml/Vector3f;"));
        prependInsn(clinit, init);

        // Helpers: borrowPose, borrowTempBufs, rotAxisDeg, copyStarV3
        MethodNode bp = new MethodNode(SYN_PRIV_STAT, "oalgo$borrowPose", "()Lcom/mojang/blaze3d/vertex/PoseStack;", null, null);
        {
            LabelNode popLoop = new LabelNode(), done = new LabelNode();
            InsnList il = bp.instructions;
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$POSE", "Lcom/mojang/blaze3d/vertex/PoseStack;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/vertex/PoseStack", "setIdentity", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(bp);
        }
        MethodNode bt = new MethodNode(SYN_PRIV_STAT, "oalgo$borrowTempBufs", "()Ljava/util/ArrayList;", null, null);
        bt.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$TEMP_BUFS", "Ljava/util/ArrayList;"));
        bt.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "clear", "()V", false));
        bt.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$TEMP_BUFS", "Ljava/util/ArrayList;"));
        bt.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(bt);

        MethodNode rotX = new MethodNode(SYN_PRIV_STAT, "oalgo$rotX", "(F)Lorg/joml/Quaternionf;", null, null);
        rotX.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$QUATS", "[Lorg/joml/Quaternionf;"));
        rotX.instructions.add(new InsnNode(Opcodes.ICONST_0));
        rotX.instructions.add(new InsnNode(Opcodes.AALOAD));
        rotX.instructions.add(new VarInsnNode(Opcodes.FLOAD, 0));
        rotX.instructions.add(new LdcInsnNode(0.017453292F));
        rotX.instructions.add(new InsnNode(Opcodes.FMUL));
        rotX.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Quaternionf", "rotationX", "(F)Lorg/joml/Quaternionf;", false));
        rotX.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(rotX);

        MethodNode rotY = new MethodNode(SYN_PRIV_STAT, "oalgo$rotY", "(F)Lorg/joml/Quaternionf;", null, null);
        rotY.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$QUATS", "[Lorg/joml/Quaternionf;"));
        rotY.instructions.add(new InsnNode(Opcodes.ICONST_1));
        rotY.instructions.add(new InsnNode(Opcodes.AALOAD));
        rotY.instructions.add(new VarInsnNode(Opcodes.FLOAD, 0));
        rotY.instructions.add(new LdcInsnNode(0.017453292F));
        rotY.instructions.add(new InsnNode(Opcodes.FMUL));
        rotY.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Quaternionf", "rotationY", "(F)Lorg/joml/Quaternionf;", false));
        rotY.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(rotY);

        MethodNode rotZ = new MethodNode(SYN_PRIV_STAT, "oalgo$rotZ", "(F)Lorg/joml/Quaternionf;", null, null);
        rotZ.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$QUATS", "[Lorg/joml/Quaternionf;"));
        rotZ.instructions.add(new InsnNode(Opcodes.ICONST_2));
        rotZ.instructions.add(new InsnNode(Opcodes.AALOAD));
        rotZ.instructions.add(new VarInsnNode(Opcodes.FLOAD, 0));
        rotZ.instructions.add(new LdcInsnNode(0.017453292F));
        rotZ.instructions.add(new InsnNode(Opcodes.FMUL));
        rotZ.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Quaternionf", "rotationZ", "(F)Lorg/joml/Quaternionf;", false));
        rotZ.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(rotZ);

        MethodNode copyV3 = new MethodNode(SYN_PRIV_STAT, "oalgo$starV3", "(Lorg/joml/Vector3fc;I)Lorg/joml/Vector3f;", null, null);
        copyV3.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$STAR_V3", "[Lorg/joml/Vector3f;"));
        copyV3.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        copyV3.instructions.add(new InsnNode(Opcodes.AALOAD));
        copyV3.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        copyV3.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Vector3f", "set", "(Lorg/joml/Vector3fc;)Lorg/joml/Vector3f;", false));
        copyV3.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(copyV3);

        // Rewrite render(): new PoseStack() and new ArrayList()
        MethodNode rM = findMethod(cn, "render", "(Lnet/minecraft/client/renderer/state/level/SkyRenderState;Lnet/minecraft/client/renderer/SkyRenderer;)V");
        int rPose = 0, rList = 0;
        for (AbstractInsnNode n = rM.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("com/mojang/blaze3d/vertex/PoseStack")) {
                AbstractInsnNode d = nextReal(ti.getNext());
                AbstractInsnNode im = nextReal(d.getNext());
                if (d.getOpcode() == Opcodes.DUP && im instanceof MethodInsnNode mi && mi.name.equals("<init>") && mi.desc.equals("()V")) {
                    nxt = im.getNext();
                    rM.instructions.insertBefore(ti, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$borrowPose", "()Lcom/mojang/blaze3d/vertex/PoseStack;", false));
                    removeRange(rM.instructions, ti, im);
                    rPose++;
                }
            } else if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("java/util/ArrayList")) {
                AbstractInsnNode d = nextReal(ti.getNext());
                AbstractInsnNode im = nextReal(d.getNext());
                if (d.getOpcode() == Opcodes.DUP && im instanceof MethodInsnNode mi && mi.name.equals("<init>") && mi.desc.equals("()V")) {
                    nxt = im.getNext();
                    rM.instructions.insertBefore(ti, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$borrowTempBufs", "()Ljava/util/ArrayList;", false));
                    removeRange(rM.instructions, ti, im);
                    rList++;
                }
            }
            n = nxt;
        }
        if (rPose != 1 || rList != 1) {
            throw new IllegalStateException("DimensionRenderer.render pose=" + rPose + " list=" + rList);
        }

        // Rewrite renderSkybox(): Axis.XP/YP/ZP.rotationDegrees(f) -> oalgo$rotX/Y/Z(f)
        int rotHits = 0;
        MethodNode sbM = findMethod(cn, "renderSkybox", "(Lcom/mojang/renderpearl/api/commands/RenderPass;Lcom/mojang/blaze3d/vertex/PoseStack;F)V");
        for (AbstractInsnNode n = sbM.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && fi.owner.equals("com/mojang/math/Axis")
                    && (fi.name.equals("XP") || fi.name.equals("YP") || fi.name.equals("ZP"))) {
                // Find following Axis.rotationDegrees
                AbstractInsnNode scan = fi.getNext();
                while (scan != null && !(scan instanceof MethodInsnNode mi && mi.owner.equals("com/mojang/math/Axis") && mi.name.equals("rotationDegrees"))) {
                    scan = scan.getNext();
                }
                if (scan != null) {
                    String rotName = fi.name.equals("XP") ? "oalgo$rotX" : fi.name.equals("YP") ? "oalgo$rotY" : "oalgo$rotZ";
                    sbM.instructions.remove(fi);
                    sbM.instructions.set(scan, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, rotName, "(F)Lorg/joml/Quaternionf;", false));
                    rotHits++;
                }
            }
            n = nxt;
        }

        // Rewrite writeTransformCopy callsites in all DimensionRenderer methods
        int wtHits = 0;
        for (MethodNode m : cn.methods) {
            if (m.name.startsWith("oalgo$")) continue;
            wtHits += rewriteWriteTransformAllocs(cn, m);
        }
        if (wtHits < 3) {
            throw new IllegalStateException("DimensionRenderer writeTransformCopy rewrites=" + wtHits + " (expected >=3)");
        }

        // Rewrite new Vector3f(Vector3fc) copy allocations inside renderOneShootingStar
        int starHits = 0;
        for (MethodNode m : cn.methods) {
            if (!m.name.equals("renderOneShootingStar")) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
                AbstractInsnNode nxt = n.getNext();
                if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("org/joml/Vector3f") && starHits < 16) {
                    AbstractInsnNode d = nextReal(ti.getNext());
                    if (d != null && d.getOpcode() == Opcodes.DUP) {
                        // Look ahead for matching <init>(Lorg/joml/Vector3fc;)V before any nested NEW Vector3f
                        AbstractInsnNode scan = d.getNext();
                        boolean nested = false;
                        MethodInsnNode matchInit = null;
                        while (scan != null) {
                            if (scan instanceof TypeInsnNode t2 && t2.getOpcode() == Opcodes.NEW && t2.desc.equals("org/joml/Vector3f")) {
                                nested = true;
                                break;
                            }
                            if (scan instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                                    && mi.owner.equals("org/joml/Vector3f") && mi.name.equals("<init>")) {
                                if (mi.desc.equals("(Lorg/joml/Vector3fc;)V")) matchInit = mi;
                                break;
                            }
                            scan = scan.getNext();
                        }
                        if (!nested && matchInit != null) {
                            nxt = matchInit.getNext();
                            InsnList rep = new InsnList();
                            rep.add(new IntInsnNode(Opcodes.BIPUSH, starHits++));
                            rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$starV3", "(Lorg/joml/Vector3fc;I)Lorg/joml/Vector3f;", false));
                            m.instructions.insertBefore(matchInit, rep);
                            m.instructions.remove(matchInit);
                            m.instructions.remove(d);
                            m.instructions.remove(ti);
                        }
                    }
                }
                n = nxt;
            }
        }
        System.out.println("  DimensionRenderer stats: rot=" + rotHits + " writeTransform=" + wtHits + " starV3=" + starHits);
        addMarker(cn, "oalgo$skyOptV1");
    }

    private static void patchSkyConstellationRenderer(ClassNode cn) {
        if (hasField(cn, "oalgo$constOptV1")) return;
        addTransformScratchHelpers(cn);
        MethodNode m = findMethod(cn, "renderOne", "(Lcom/mojang/renderpearl/api/commands/RenderPass;Lfr/tathan/sky_aesthetics/client/settings/Constellation;Lcom/mojang/blaze3d/vertex/PoseStack;F)V");
        int v4Hits = 0, v3Hits = 0, m4Hits = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("org/joml/Vector4f")) {
                AbstractInsnNode d = nextReal(ti.getNext());
                if (d != null && d.getOpcode() == Opcodes.DUP) {
                    AbstractInsnNode scan = d.getNext();
                    while (scan != null && !(scan instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL && mi.owner.equals("org/joml/Vector4f") && mi.name.equals("<init>") && mi.desc.equals("(FFFF)V"))) {
                        scan = scan.getNext();
                    }
                    if (scan != null) {
                        nxt = scan.getNext();
                        m.instructions.set(scan, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$packV4", "(FFFF)Lorg/joml/Vector4f;", false));
                        m.instructions.remove(d);
                        m.instructions.remove(ti);
                        v4Hits++;
                    }
                }
            } else if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("org/joml/Vector3f")) {
                AbstractInsnNode d = nextReal(ti.getNext());
                AbstractInsnNode init = d != null ? nextReal(d.getNext()) : null;
                if (d != null && d.getOpcode() == Opcodes.DUP && init instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL && mi.owner.equals("org/joml/Vector3f") && mi.name.equals("<init>") && mi.desc.equals("()V")) {
                    nxt = init.getNext();
                    m.instructions.insertBefore(ti, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$zeroV3", "()Lorg/joml/Vector3f;", false));
                    removeRange(m.instructions, ti, init);
                    v3Hits++;
                }
            } else if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("org/joml/Matrix4f")) {
                AbstractInsnNode d = nextReal(ti.getNext());
                AbstractInsnNode init = d != null ? nextReal(d.getNext()) : null;
                if (d != null && d.getOpcode() == Opcodes.DUP && init instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL && mi.owner.equals("org/joml/Matrix4f") && mi.name.equals("<init>") && mi.desc.equals("()V")) {
                    nxt = init.getNext();
                    m.instructions.insertBefore(ti, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$idM4", "()Lorg/joml/Matrix4f;", false));
                    removeRange(m.instructions, ti, init);
                    m4Hits++;
                }
            }
            n = nxt;
        }
        if (v4Hits != 1 || v3Hits != 1 || m4Hits != 1) {
            throw new IllegalStateException("ConstellationRenderer.renderOne hits v4=" + v4Hits + " v3=" + v3Hits + " m4=" + m4Hits);
        }
        addMarker(cn, "oalgo$constOptV1");
    }

    // ------------------------------------------------------------------ 5. FZZY-EFFECTS-SUITE
    private static void patchFzzyConfigApiImpl(ClassNode cn) {
        if (hasField(cn, "oalgo$fzzyCfgOptV1")) return;
        cn.fields.add(new FieldNode(SYN_PRIV_STAT_FIN, "oalgo$LOCK", "Ljava/lang/Object;", null, null));
        cn.fields.add(new FieldNode(SYN_PRIV_STAT_FIN, "oalgo$FIELD_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;", null, null));
        MethodNode clinit = ensureClinit(cn);
        InsnList init = new InsnList();
        init.add(new TypeInsnNode(Opcodes.NEW, "java/lang/Object"));
        init.add(new InsnNode(Opcodes.DUP));
        init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$LOCK", "Ljava/lang/Object;"));
        init.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ConcurrentHashMap"));
        init.add(new InsnNode(Opcodes.DUP));
        init.add(new InsnNode(Opcodes.ICONST_4));
        init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "(I)V", false));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$FIELD_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
        prependInsn(clinit, init);

        // Cached getDeclaredField(name) + setAccessible(true) helper
        MethodNode cf = new MethodNode(SYN_PRIV_STAT, "oalgo$cachedField", "(Ljava/lang/Class;Ljava/lang/String;)Ljava/lang/reflect/Field;", null, new String[]{"java/lang/NoSuchFieldException"});
        {
            LabelNode miss = new LabelNode();
            InsnList il = cf.instructions;
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$FIELD_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/reflect/Field"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, miss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(miss);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"java/lang/Class", "java/lang/String", "java/lang/reflect/Field"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getDeclaredField", "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "setAccessible", "(Z)V", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$FIELD_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(cf);
        }

        // Replace getDeclaredField calls inside getWrapperLookup$fzzy_config & serialize parallel init with oalgo$LOCK
        MethodNode orig = findMethod(cn, "getWrapperLookup$fzzy_config", "()Lnet/minecraft/core/HolderLookup$Provider;");
        int gdfHits = 0;
        for (AbstractInsnNode n = orig.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/lang/Class") && mi.name.equals("getDeclaredField") && mi.desc.equals("(Ljava/lang/String;)Ljava/lang/reflect/Field;")) {
                mi.setOpcode(Opcodes.INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = "oalgo$cachedField";
                mi.desc = "(Ljava/lang/Class;Ljava/lang/String;)Ljava/lang/reflect/Field;";
                gdfHits++;
            }
        }
        orig.name = "oalgo$getWrapperLookupImpl";
        orig.access = (orig.access & ~Opcodes.ACC_PUBLIC) | Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;

        // Wrapper: fast volatile/static read, else synchronized(oalgo$LOCK) { return oalgo$getWrapperLookupImpl(); }
        MethodNode wrap = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL, "getWrapperLookup$fzzy_config", orig.desc, orig.signature, null);
        {
            LabelNode slow = new LabelNode(), tryS = new LabelNode(), tryE = new LabelNode(), catchH = new LabelNode();
            wrap.tryCatchBlocks.add(new TryCatchBlockNode(tryS, tryE, catchH, null));
            InsnList il = wrap.instructions;
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "wrapperLookup", "Lnet/minecraft/core/HolderLookup$Provider;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, slow));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(slow);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, "net/minecraft/core/HolderLookup$Provider"}, 0, new Object[]{}));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$LOCK", "Ljava/lang/Object;"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new InsnNode(Opcodes.MONITORENTER));
            il.add(tryS);
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "oalgo$getWrapperLookupImpl", orig.desc, false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.MONITOREXIT));
            il.add(tryE);
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(catchH);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{cn.name, "net/minecraft/core/HolderLookup$Provider", "java/lang/Object"}, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.MONITOREXIT));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new InsnNode(Opcodes.ATHROW));
            cn.methods.add(wrap);
        }
        System.out.println("  ConfigApiImpl getDeclaredField cached=" + gdfHits);
        addMarker(cn, "oalgo$fzzyCfgOptV1");
    }

    private static void patchFzzyEntityTickerManager(ClassNode cn) {
        if (hasField(cn, "oalgo$etmOptV1")) return;
        MethodNode mn = findMethod(cn, "removeTickerFromEntity", "(Lnet/minecraft/world/entity/Entity;Leinstein/subtle_effects/ticking/tickers/entity/EntityTicker;)V");
        mn.name = "oalgo$removeTickerFromEntityImpl";
        mn.access = (mn.access & ~Opcodes.ACC_PUBLIC) | Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;
        MethodNode wrap = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "removeTickerFromEntity", mn.desc, mn.signature, null);
        {
            LabelNode ok = new LabelNode();
            InsnList il = wrap.instructions;
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "TRACKED_ENTITIES", "Lit/unimi/dsi/fastutil/ints/Int2ObjectMap;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "getId", "()I", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/ints/Int2ObjectMap", "containsKey", "(I)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, ok));
            il.add(new InsnNode(Opcodes.RETURN));
            il.add(ok);
            il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$removeTickerFromEntityImpl", mn.desc, false));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(wrap);
        }
        addMarker(cn, "oalgo$etmOptV1");
    }

    private static void patchFzzyBlockStateBaseMixin(ClassNode cn) {
        if (hasField(cn, "oalgo$bsbOptV1")) return;
        MethodNode mn = findMethod(cn, "subtleEffects$findProperty", "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/block/state/properties/IntegerProperty;)Lnet/minecraft/world/level/block/state/properties/IntegerProperty;");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode retNull = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "hasProperty", "(Lnet/minecraft/world/level/block/state/properties/Property;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, retNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(retNull);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
        addMarker(cn, "oalgo$bsbOptV1");
    }
}
"""


def compile_patcher(tdir: Path, javac: str, asm_cp: str) -> None:
    src = tdir / "Slice6Patcher.java"
    src.write_text(TRANSFORMER_JAVA, encoding="utf-8")
    r = subprocess.run([javac, "--release", "21", "-cp", asm_cp, str(src)], capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stderr.decode('utf-8', 'replace')}")


def run_patcher(tdir: Path, java: str, asm_cp: str, *args: str) -> None:
    cp = f"{tdir}{os.pathsep}{asm_cp}"
    r = subprocess.run([java, "-cp", cp, "Slice6Patcher", *args], capture_output=True)
    out = r.stdout.decode("utf-8", "replace").strip()
    if out:
        print(out)
    if r.returncode != 0:
        raise RuntimeError(f"Slice6Patcher {' '.join(args[:1])} failed:\n{r.stderr.decode('utf-8', 'replace')}")


def check_jar_bytes(data_map: dict[str, bytes], checks: tuple[tuple[str, bytes], ...]) -> bool:
    for entry, marker in checks:
        raw = data_map.get(entry)
        if raw is None or marker not in raw:
            return False
    return True


def is_sable_patched(jar_path: Path) -> bool:
    if not jar_path.is_file():
        return True
    with zipfile.ZipFile(jar_path, "r") as z:
        if VEIL_INNER not in z.namelist():
            return True
        inner = z.read(VEIL_INNER)
    with zipfile.ZipFile(io.BytesIO(inner), "r") as vz:
        for entry, marker in VEIL_CHECKS:
            if entry not in vz.namelist() or marker not in vz.read(entry):
                return False
    return True


def is_outer_jar_patched(jar_path: Path) -> bool:
    if not jar_path.is_file():
        return True
    name = jar_path.name
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        if name in JAR_CHECKS:
            for entry, marker in JAR_CHECKS[name]:
                if entry not in names or marker not in z.read(entry):
                    return False
        if name == ETF_JAR:
            bb = "traben/entity_texture_features/mixin/mixins/vertexconsumers/MixinBufferBuilder.class"
            if bb not in names or b"isPresent" not in z.read(bb):
                return False
        if name in ASSET_RULES and ASSET_MARKER not in names:
            return False
    return True


def rewrite_jar_with_edits(
    jar_path: Path,
    replacements: dict[str, bytes],
    deletions: set[str],
    additions: dict[str, bytes],
) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".s6tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    fn = info.filename
                    if is_signature_entry(fn) or fn in deletions or fn in seen:
                        continue
                    seen.add(fn)
                    data = replacements.get(fn)
                    if data is None:
                        data = zin.read(fn)
                    oi = zipfile.ZipInfo(fn, date_time=FIXED_DT)
                    oi.external_attr = info.external_attr
                    oi.internal_attr = info.internal_attr
                    oi.create_system = info.create_system
                    oi.comment = info.comment
                    oi.extra = b""
                    if info.is_dir() or fn.startswith("META-INF/jarjar/") or info.compress_type == zipfile.ZIP_STORED:
                        oi.compress_type = zipfile.ZIP_STORED
                        oi.file_size = len(data)
                        oi.compress_size = len(data)
                        oi.CRC = zlib.crc32(data) & 0xFFFFFFFF
                        zout.writestr(oi, data, compress_type=zipfile.ZIP_STORED)
                    else:
                        oi.compress_type = zipfile.ZIP_DEFLATED
                        zout.writestr(oi, data, compress_type=zipfile.ZIP_DEFLATED)
                for fn, data in sorted(additions.items()):
                    if fn in seen:
                        continue
                    oi = zipfile.ZipInfo(fn, date_time=FIXED_DT)
                    oi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(oi, data, compress_type=zipfile.ZIP_DEFLATED)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def rewrite_nested_zip(inner_bytes: bytes, replacements: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(inner_bytes), "r") as zin:
        seen: set[str] = set()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for info in zin.infolist():
                fn = info.filename
                if is_signature_entry(fn) or fn in seen:
                    continue
                seen.add(fn)
                data = replacements.get(fn)
                if data is None:
                    data = zin.read(fn)
                oi = zipfile.ZipInfo(fn, date_time=FIXED_DT)
                oi.external_attr = info.external_attr
                oi.internal_attr = info.internal_attr
                oi.create_system = info.create_system
                oi.comment = info.comment
                oi.extra = b""
                if info.is_dir() or fn.startswith("META-INF/jarjar/") or info.compress_type == zipfile.ZIP_STORED:
                    oi.compress_type = zipfile.ZIP_STORED
                    oi.file_size = len(data)
                    oi.compress_size = len(data)
                    oi.CRC = zlib.crc32(data) & 0xFFFFFFFF
                    zout.writestr(oi, data, compress_type=zipfile.ZIP_STORED)
                else:
                    oi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(oi, data, compress_type=zipfile.ZIP_DEFLATED)
    out = buf.getvalue()
    with zipfile.ZipFile(io.BytesIO(out), "r") as zchk:
        bad = zchk.testzip()
        if bad is not None:
            raise RuntimeError(f"CORRUPT_NESTED_ZIP: {bad}")
    return out


def patch_class_via_java(tdir: Path, java: str, asm_cp: str, target_key: str, raw: bytes) -> bytes:
    in_p = tdir / f"{target_key}_in.class"
    out_p = tdir / f"{target_key}_out.class"
    in_p.write_bytes(raw)
    run_patcher(tdir, java, asm_cp, target_key, str(in_p), str(out_p))
    return out_p.read_bytes()


def resize_png_via_java(tdir: Path, java: str, asm_cp: str, label: str, raw: bytes, max_w: int, max_h: int) -> bytes:
    in_p = tdir / f"{label}_in.png"
    out_p = tdir / f"{label}_out.png"
    in_p.write_bytes(raw)
    run_patcher(tdir, java, asm_cp, "resize", str(in_p), str(out_p), str(max_w), str(max_h))
    resized = out_p.read_bytes()
    return resized if len(resized) < len(raw) else raw


def apply_all(mods_dir: Path, asm_dir: str | None) -> None:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)

    with tempfile.TemporaryDirectory(prefix="oalgo_s6_") as td:
        tdir = Path(td)
        compile_patcher(tdir, javac, asm_cp)

        # 1. Veil inside sable-neoforge-26.4-2.0.7.jar
        sable_path = mods_dir / SABLE_JAR
        if sable_path.is_file() and not is_sable_patched(sable_path):
            print(f"[apply] {SABLE_JAR} ({VEIL_INNER})")
            with zipfile.ZipFile(sable_path, "r") as sz:
                inner = sz.read(VEIL_INNER)
            reps: dict[str, bytes] = {}
            with zipfile.ZipFile(io.BytesIO(inner), "r") as vz:
                for key, entry in (
                    ("veil_bloom", "foundry/veil/impl/client/render/pipeline/VeilBloomRenderer.class"),
                    ("veil_target", "foundry/veil/api/client/render/gpu/NativeBloomTarget.class"),
                    ("veil_lease", "foundry/veil/api/client/render/gpu/NativeBloomTarget$Lease.class"),
                    ("veil_fp", "foundry/veil/impl/client/render/pipeline/VeilFirstPersonRenderer.class"),
                    ("veil_pgr_mixin", "foundry/veil/mixin/pipeline/client/PipelineGameRendererMixin.class"),
                ):
                    reps[entry] = patch_class_via_java(tdir, java, asm_cp, key, vz.read(entry))
            new_inner = rewrite_nested_zip(inner, reps)
            rewrite_jar_with_edits(sable_path, {VEIL_INNER: new_inner}, set(), {})

        # 2. Bytecode + asset patches on outer JARs
        jar_targets: dict[str, list[tuple[str, str]]] = {
            ETF_JAR: [
                ("etf_mgr", "traben/entity_texture_features/features/ETFManager.class"),
                ("etf_mc", "traben/entity_texture_features/mixin/mixins/reloading/MixinMinecraftClient.class"),
                ("etf_blocks", "traben/entity_texture_features/features/property_reading/properties/optifine_properties/BlocksProperty.class"),
                ("etf_item", "traben/entity_texture_features/features/property_reading/properties/etf_properties/ItemProperty.class"),
                ("etf_state", "traben/entity_texture_features/features/state/ETFState.class"),
                ("etf_bb_mixin", "traben/entity_texture_features/mixin/mixins/vertexconsumers/MixinBufferBuilder.class"),
            ],
            GECKO_JAR: [
                ("gecko_ap", "com/geckolib/animation/AnimationProcessor.class"),
            ],
            SKY_JAR: [
                ("sky_dim", "fr/tathan/sky_aesthetics/client/DimensionRenderer.class"),
                ("sky_const", "fr/tathan/sky_aesthetics/client/ConstellationRenderer.class"),
            ],
            FZZY_JAR: [
                ("fzzy_cfg", "me/fzzyhmstrs/fzzy_config/impl/ConfigApiImpl.class"),
                ("fzzy_etm", "einstein/subtle_effects/ticking/tickers/entity/EntityTickerManager.class"),
                ("fzzy_bsb", "einstein/subtle_effects/mixin/client/block/BlockStateBaseMixin.class"),
            ],
            VQ_JAR: [],
        }

        for jar_name, class_jobs in jar_targets.items():
            jp = mods_dir / jar_name
            if not jp.is_file() or is_outer_jar_patched(jp):
                continue
            print(f"[apply] {jar_name}")
            reps = {}
            dels: set[str] = set()
            adds: dict[str, bytes] = {}
            with zipfile.ZipFile(jp, "r") as z:
                names = set(z.namelist())
                for key, entry in class_jobs:
                    reps[entry] = patch_class_via_java(tdir, java, asm_cp, key, z.read(entry))
                if jar_name in ASSET_RULES and ASSET_MARKER not in names:
                    for asset_name, (action, mw, mh) in ASSET_RULES[jar_name].items():
                        if asset_name not in names:
                            continue
                        if action == "delete":
                            dels.add(asset_name)
                            print(f"DELETE {jar_name}!/{asset_name} ({len(z.read(asset_name))} B)")
                        elif action == "resize":
                            lbl = f"{jar_name}_{asset_name}".replace(".", "_").replace("/", "_")
                            raw_png = z.read(asset_name)
                            new_png = resize_png_via_java(tdir, java, asm_cp, lbl, raw_png, mw, mh)
                            if len(new_png) < len(raw_png):
                                reps[asset_name] = new_png
                    adds[ASSET_MARKER] = b"oalgo_opt_s6_assets_v1\n"
            rewrite_jar_with_edits(jp, reps, dels, adds)


def main() -> int:
    ap = argparse.ArgumentParser(description="OalgoCraft MC 26.4 Slice 6 optimization patcher")
    ap.add_argument("--mods", required=True, help="Directory containing target mod JARs")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 if all present targets patched, 1 if pending")
    mode.add_argument("--apply", action="store_true", help="Apply patches idempotently")
    ap.add_argument("--asm-dir", default=None, help="Optional OW2 ASM 9 directory")
    args = ap.parse_args()

    mods_dir = Path(args.mods)
    if not mods_dir.is_dir():
        print(f"ERROR: --mods directory not found: {mods_dir}", file=sys.stderr)
        return 2

    all_jars = [SABLE_JAR, ETF_JAR, GECKO_JAR, SKY_JAR, FZZY_JAR, VQ_JAR]
    present = [j for j in all_jars if (mods_dir / j).is_file()]
    if not present:
        print(f"ERROR: no Slice 6 target JARs found in {mods_dir}", file=sys.stderr)
        return 2

    if args.check:
        pending = []
        if (mods_dir / SABLE_JAR).is_file() and not is_sable_patched(mods_dir / SABLE_JAR):
            pending.append(f"{SABLE_JAR}!/{VEIL_INNER}")
        for j in (ETF_JAR, GECKO_JAR, SKY_JAR, FZZY_JAR, VQ_JAR):
            jp = mods_dir / j
            if jp.is_file() and not is_outer_jar_patched(jp):
                pending.append(j)
        if pending:
            print(f"PENDING ({len(pending)}): {', '.join(pending)}")
            return 1
        print(f"OK: all {len(present)} present Slice 6 target JARs patched")
        return 0

    try:
        apply_all(mods_dir, args.asm_dir)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    # Post-apply check
    still = []
    if (mods_dir / SABLE_JAR).is_file() and not is_sable_patched(mods_dir / SABLE_JAR):
        still.append(SABLE_JAR)
    for j in (ETF_JAR, GECKO_JAR, SKY_JAR, FZZY_JAR, VQ_JAR):
        jp = mods_dir / j
        if jp.is_file() and not is_outer_jar_patched(jp):
            still.append(j)
    if still:
        print(f"ERROR: post-apply check failed for {still}", file=sys.stderr)
        return 2
    print("APPLY OK: all present Slice 6 target JARs patched & verified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
