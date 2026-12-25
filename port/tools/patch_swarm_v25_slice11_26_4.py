#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Slice 11 suites (MC 26.4).

Targets (auto-detected by JAR entries; supports outer JARs and TRender JiJ inside TR7ZW-Suite):
1. TR7ZW-Suite-26.4.jar:
   - dev/tr7zw/entityculling/CullTask: null-guard Cullable position, velocity, and boundingBox
     on CullThread before dereferencing (prevents NPE aborting cull pass into 50ms backoff).
   - dev/tr7zw/skinlayers/SkinUtil: close Resource.open() InputStream in try/finally via
     oalgo$readAndClose(Resource) so NativeImage.read failures cannot leak file handles.
   - Nested META-INF/jarjar/TRender-1.0.18-26.4-neoforge-SNAPSHOT.jar (repacked ZIP_STORED):
     * dev/tr7zw/trender/gui/widget/WText: SDL3 left-click (button != 1 instead of button != 0);
       replace bogus hud.getChat().captureClickableText with ClickableStyleFinder.accept on
       this line (plus wrappedLines null guard).
     * dev/tr7zw/trender/gui/widget/WLabel: replace bogus hud.getChat().captureClickableText
       with ClickableStyleFinder.accept on this label's VisualOrderText.
     * dev/tr7zw/trender/gui/widget/WScrollPanel: fix copy-paste scrollingVertically ->
       scrollingHorizontally in hasHorizontalScrollbar().
     * dev/tr7zw/trender/gui/widget/WTextField: return string.length() + scrollOffset when
       clicking past end of scrolled text in getCaretPosition(int).
     * dev/tr7zw/trender/gui/client/Scissors & Scissors$Frame: wire push/pop to
       GuiGraphicsExtractor.enableScissor/disableScissor when RenderContext is non-null, and
       fix Frame.close() peekLast() -> peekFirst() to match ArrayDeque.push()/pop().
2. ETF-EMF-Suite-26.4.jar:
   - traben/entity_texture_features/mixin/mixins/MixinIdentifier: initialize
     EXCUSED_ILLEGAL_PATHS with ConcurrentHashMap.newKeySet() instead of HashSet (safe under
     concurrent Identifier.isValidPath calls across resource reload / Netty / worker threads).
3. FancyMenu-Suite-26.4.jar:
   - de/keksuccino/melody/resources/audio/SimpleAudioFactory: set connect (10s) and read (15s)
     timeouts on HttpURLConnection in openWebResourceStream (called on Render thread).
   - de/keksuccino/konkrete/web/WebUtils: set connect (10s) and read (15s) timeouts on
     HttpURLConnection in isValidUrl.
   - de/keksuccino/fancymenu/util/file/ReleasableZipFile,
     de/keksuccino/fancymenu/util/resource/resources/texture/afma/AfmaDecoder,
     de/keksuccino/fancymenu/util/resource/resources/texture/fma/FmaDecoder:
     remap missing org.apache.commons.compress.archivers.zip.{ZipFile,ZipArchiveEntry} to
     JDK java.util.zip.{ZipFile,ZipEntry} (getEntries -> entries) so AFMA/FMA archives do not
     throw NoClassDefFoundError (commons-compress is absent from all 133 JARs and libs).

Uses OW2 ASM ClassWriter.COMPUTE_MAXS with explicit F_NEW frames (never COMPUTE_FRAMES),
CheckClassAdapter + BasicVerifier on every modified class.

Usage:
  python -B patch_swarm_v25_slice11_26_4.py --check <jar>...
  python -B patch_swarm_v25_slice11_26_4.py --apply <jar>...
  python -B patch_swarm_v25_slice11_26_4.py --self-test <jar>...
Exit code: 0 ok/applied/up-to-date, 1 unpatched (--check) or test failure, 2 mismatch/error.
"""
from __future__ import annotations

import argparse
import io
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
TRENDER_JIJ_ENTRY = "META-INF/jarjar/TRender-1.0.18-26.4-neoforge-SNAPSHOT.jar"

TR7ZW_OUTER_TARGETS = (
    "dev/tr7zw/entityculling/CullTask.class",
    "dev/tr7zw/skinlayers/SkinUtil.class",
)
TRENDER_TARGETS = (
    "dev/tr7zw/trender/gui/widget/WText.class",
    "dev/tr7zw/trender/gui/widget/WLabel.class",
    "dev/tr7zw/trender/gui/widget/WScrollPanel.class",
    "dev/tr7zw/trender/gui/widget/WTextField.class",
    "dev/tr7zw/trender/gui/client/Scissors.class",
    "dev/tr7zw/trender/gui/client/Scissors$Frame.class",
)
ETF_TARGETS = (
    "traben/entity_texture_features/mixin/mixins/MixinIdentifier.class",
)
FM_TARGETS = (
    "de/keksuccino/melody/resources/audio/SimpleAudioFactory.class",
    "de/keksuccino/konkrete/web/WebUtils.class",
    "de/keksuccino/fancymenu/util/file/ReleasableZipFile.class",
    "de/keksuccino/fancymenu/util/resource/resources/texture/afma/AfmaDecoder.class",
    "de/keksuccino/fancymenu/util/resource/resources/texture/fma/FmaDecoder.class",
)

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.commons.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;
import static org.objectweb.asm.Opcodes.*;

public final class PatchSlice11 {
    static final String CULL_TASK = "dev/tr7zw/entityculling/CullTask";
    static final String CULLABLE = "dev/tr7zw/entityculling/access/Cullable";
    static final String ECMB = "dev/tr7zw/entityculling/EntityCullingModBase";
    static final String EC_CFG = "dev/tr7zw/entityculling/versionless/Config";
    static final String OCCL = "dev/tr7zw/entityculling/versionless/occlusionculling/OcclusionCulling";
    static final String VEC3D = "dev/tr7zw/entityculling/versionless/occlusionculling/util/Vec3d";
    static final String VEC3 = "net/minecraft/world/phys/Vec3";
    static final String AABB = "net/minecraft/world/phys/AABB";
    static final String BP = "net/minecraft/core/BlockPos";
    static final String POS = "net/minecraft/core/Position";
    static final String SKIN_UTIL = "dev/tr7zw/skinlayers/SkinUtil";
    static final String RESOURCE = "net/minecraft/server/packs/resources/Resource";
    static final String NATIVE_IMAGE = "com/mojang/blaze3d/platform/NativeImage";
    static final String WTEXT = "dev/tr7zw/trender/gui/widget/WText";
    static final String WLABEL = "dev/tr7zw/trender/gui/widget/WLabel";
    static final String WSCROLL = "dev/tr7zw/trender/gui/widget/WScrollPanel";
    static final String WTFIELD = "dev/tr7zw/trender/gui/widget/WTextField";
    static final String SCISSORS = "dev/tr7zw/trender/gui/client/Scissors";
    static final String SCISSORS_FRAME = "dev/tr7zw/trender/gui/client/Scissors$Frame";
    static final String RCTX = "dev/tr7zw/trender/gui/client/RenderContext";
    static final String GGX = "net/minecraft/client/gui/GuiGraphicsExtractor";
    static final String TALIGN = "dev/tr7zw/trender/gui/impl/client/TextAlignment";
    static final String HALIGN = "dev/tr7zw/trender/gui/widget/data/HorizontalAlignment";
    static final String VALIGN = "dev/tr7zw/trender/gui/widget/data/VerticalAlignment";
    static final String MC = "net/minecraft/client/Minecraft";
    static final String FONT = "net/minecraft/client/gui/Font";
    static final String FINDER = "net/minecraft/client/gui/ActiveTextCollector$ClickableStyleFinder";
    static final String FCS = "net/minecraft/util/FormattedCharSequence";
    static final String COMP = "net/minecraft/network/chat/Component";
    static final String STYLE = "net/minecraft/network/chat/Style";
    static final String MIXIN_ID = "traben/entity_texture_features/mixin/mixins/MixinIdentifier";
    static final String SIMPLE_AUDIO = "de/keksuccino/melody/resources/audio/SimpleAudioFactory";
    static final String WEB_UTILS = "de/keksuccino/konkrete/web/WebUtils";
    static final String HTTP = "java/net/HttpURLConnection";
    static final String RELEASABLE_ZIP = "de/keksuccino/fancymenu/util/file/ReleasableZipFile";
    static final String AFMA_DECODER = "de/keksuccino/fancymenu/util/resource/resources/texture/afma/AfmaDecoder";
    static final String FMA_DECODER = "de/keksuccino/fancymenu/util/resource/resources/texture/fma/FmaDecoder";
    static final String CC_ZIP = "org/apache/commons/compress/archivers/zip/ZipFile";
    static final String CC_ENTRY = "org/apache/commons/compress/archivers/zip/ZipArchiveEntry";
    static final String JDK_ZIP = "java/util/zip/ZipFile";
    static final String JDK_ENTRY = "java/util/zip/ZipEntry";

    static void verify(byte[] bytes, String label) {
        ClassReader cr = new ClassReader(bytes);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), ClassReader.EXPAND_FRAMES);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + label + "." + mn.name + mn.desc, e);
            }
        }
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        throw new IllegalStateException("MISMATCH: missing " + cn.name + "." + name + desc);
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return true;
        }
        return false;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        n = n.getPrevious();
        while (n != null && n.getOpcode() < 0) n = n.getPrevious();
        return n;
    }

    static byte[] writeClass(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verify(out, cn.name);
        return out;
    }

    static ClassNode readClass(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    // --- 1. CullTask: null-guard Cullable pos, velocity, boundingBox ---
    static int[] patchCullTask(ClassNode cn, boolean apply) {
        String hEnt = "oalgo$cullEntity";
        String hEntDesc = "(L" + CULLABLE + ";L" + VEC3 + ";L" + VEC3D + ";)V";
        String hBe = "oalgo$cullBlockEntity";
        String hBeDesc = "(L" + CULLABLE + ";L" + VEC3 + ";L" + VEC3D + ";)V";

        // Repair pre-existing Slice 11 v1 bug: Vec3d.set(DDD) returns V, not Vec3d (4 sites + POP).
        MethodNode existingEnt = null, existingBe = null;
        for (MethodNode mn : cn.methods) {
            if (hEnt.equals(mn.name) && hEntDesc.equals(mn.desc)) existingEnt = mn;
            if (hBe.equals(mn.name) && hBeDesc.equals(mn.desc)) existingBe = mn;
        }
        if (existingEnt != null && existingBe != null) {
            int fixPending = 0;
            String badDesc = "(DDD)L" + VEC3D + ";";
            String goodDesc = "(DDD)V";
            for (MethodNode mn : new MethodNode[]{existingEnt, existingBe}) {
                for (AbstractInsnNode n : mn.instructions.toArray()) {
                    if (n instanceof MethodInsnNode mi && VEC3D.equals(mi.owner) && "set".equals(mi.name) && badDesc.equals(mi.desc)) {
                        fixPending++;
                        if (apply) {
                            mi.desc = goodDesc;
                            AbstractInsnNode nxt = nextReal(mi);
                            if (nxt != null && nxt.getOpcode() == POP) {
                                mn.instructions.remove(nxt);
                            } else {
                                throw new IllegalStateException("MISMATCH: expected POP after Vec3d.set in " + mn.name);
                            }
                        }
                    }
                }
            }
            if (fixPending > 0) return new int[]{fixPending, 0};
            return new int[]{0, 4};
        }
        if (existingEnt != null || existingBe != null) throw new IllegalStateException("MISMATCH: partial CullTask patch");

        // Locate tracingDistance field owner/desc dynamically from cullEntities
        MethodNode cullEntities = findMethod(cn, "cullEntities", "(L" + VEC3 + ";L" + VEC3D + ";)V");
        MethodNode cullBlockEntities = findMethod(cn, "cullBlockEntities", "(L" + VEC3 + ";L" + VEC3D + ";)V");
        String cfgOwner = null;
        String cfgDesc = null;
        String distOwner = null;
        String distDesc = null;
        for (AbstractInsnNode n = cullEntities.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && f.getOpcode() == GETFIELD && "config".equals(f.name) && ECMB.equals(f.owner)) {
                cfgOwner = f.owner;
                cfgDesc = f.desc;
            } else if (n instanceof FieldInsnNode f && f.getOpcode() == GETFIELD && "tracingDistance".equals(f.name)) {
                distOwner = f.owner;
                distDesc = f.desc;
            }
        }
        if (cfgOwner == null || distOwner == null) {
            throw new IllegalStateException("MISMATCH: CullTask tracingDistance lookup failed");
        }
        if (!apply) return new int[]{1, 0};

        // Add helper oalgo$cullEntity(Cullable c, Vec3 cameraMC, Vec3d camera)
        MethodNode me = new MethodNode(ACC_PRIVATE, hEnt, hEntDesc, null, null);
        {
            InsnList il = new InsnList();
            LabelNode ret = new LabelNode();
            LabelNode checkForced = new LabelNode();
            LabelNode checkGlow = new LabelNode();
            LabelNode checkPos = new LabelNode();
            LabelNode checkBox = new LabelNode();
            LabelNode checkVel = new LabelNode();
            LabelNode setUn = new LabelNode();
            // locals: 0=this, 1=c, 2=cameraMC, 3=camera, 4=pos, 5=bb, 6=vel
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, ret));
            il.add(new FieldInsnNode(GETSTATIC, ECMB, "instance", "L" + ECMB + ";"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ECMB, "isEntityDynamicWhitelisted", "(L" + CULLABLE + ";)Z", false));
            il.add(new JumpInsnNode(IFEQ, checkForced));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, CULLABLE, "setCulled", "(Z)V", true));
            il.add(new InsnNode(RETURN));

            il.add(checkForced);
            il.add(new FrameNode(F_NEW, 4, new Object[]{CULL_TASK, CULLABLE, VEC3, VEC3D}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, CULLABLE, "isForcedVisible", "()Z", true));
            il.add(new JumpInsnNode(IFNE, ret));

            il.add(checkGlow);
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, CULLABLE, "isShouldEntityAppearGlowing", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, checkPos));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, CULLABLE, "setCulled", "(Z)V", true));
            il.add(new InsnNode(RETURN));

            il.add(checkPos);
            il.add(new FrameNode(F_NEW, 4, new Object[]{CULL_TASK, CULLABLE, VEC3, VEC3D}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, CULLABLE, "getEc$Position", "()L" + VEC3 + ";", true));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new JumpInsnNode(IFNULL, setUn));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETSTATIC, ECMB, "instance", "L" + ECMB + ";"));
            il.add(new FieldInsnNode(GETFIELD, cfgOwner, "config", cfgDesc));
            il.add(new FieldInsnNode(GETFIELD, distOwner, "tracingDistance", distDesc));
            if ("I".equals(distDesc)) il.add(new InsnNode(I2D));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, VEC3, "closerThan", "(L" + POS + ";D)Z", false));
            il.add(new JumpInsnNode(IFEQ, setUn));

            il.add(checkBox);
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, CULLABLE, "getEc$BoundingBox", "()L" + AABB + ";", true));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new JumpInsnNode(IFNULL, setUn));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, AABB, "getXsize", "()D", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CULL_TASK, "hitboxLimit", "I"));
            il.add(new InsnNode(I2D));
            il.add(new InsnNode(DCMPL));
            il.add(new JumpInsnNode(IFGT, setUn));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, AABB, "getYsize", "()D", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CULL_TASK, "hitboxLimit", "I"));
            il.add(new InsnNode(I2D));
            il.add(new InsnNode(DCMPL));
            il.add(new JumpInsnNode(IFGT, setUn));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, AABB, "getZsize", "()D", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CULL_TASK, "hitboxLimit", "I"));
            il.add(new InsnNode(I2D));
            il.add(new InsnNode(DCMPL));
            il.add(new JumpInsnNode(IFGT, setUn));

            il.add(checkVel);
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, CULLABLE, "getEc$Velocity", "()L" + VEC3 + ";", true));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new JumpInsnNode(IFNULL, setUn));

            // aabbMin.set(bb.minX + clamp(v.x*5,-10,0), ...)
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CULL_TASK, "aabbMin", "L" + VEC3D + ";"));
            for (String[] axis : new String[][]{{"minX", "x"}, {"minY", "y"}, {"minZ", "z"}}) {
                il.add(new VarInsnNode(ALOAD, 5));
                il.add(new FieldInsnNode(GETFIELD, AABB, axis[0], "D"));
                il.add(new VarInsnNode(ALOAD, 6));
                il.add(new FieldInsnNode(GETFIELD, VEC3, axis[1], "D"));
                il.add(new LdcInsnNode(5.0d));
                il.add(new InsnNode(DMUL));
                il.add(new LdcInsnNode(-10.0d));
                il.add(new InsnNode(DCONST_0));
                il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "clamp", "(DDD)D", false));
                il.add(new InsnNode(DADD));
            }
            il.add(new MethodInsnNode(INVOKEVIRTUAL, VEC3D, "set", "(DDD)V", false));

            // aabbMax.set(bb.maxX + clamp(v.x*5,0,10), ...)
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CULL_TASK, "aabbMax", "L" + VEC3D + ";"));
            for (String[] axis : new String[][]{{"maxX", "x"}, {"maxY", "y"}, {"maxZ", "z"}}) {
                il.add(new VarInsnNode(ALOAD, 5));
                il.add(new FieldInsnNode(GETFIELD, AABB, axis[0], "D"));
                il.add(new VarInsnNode(ALOAD, 6));
                il.add(new FieldInsnNode(GETFIELD, VEC3, axis[1], "D"));
                il.add(new LdcInsnNode(5.0d));
                il.add(new InsnNode(DMUL));
                il.add(new InsnNode(DCONST_0));
                il.add(new LdcInsnNode(10.0d));
                il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "clamp", "(DDD)D", false));
                il.add(new InsnNode(DADD));
            }
            il.add(new MethodInsnNode(INVOKEVIRTUAL, VEC3D, "set", "(DDD)V", false));

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CULL_TASK, "culling", "L" + OCCL + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CULL_TASK, "aabbMin", "L" + VEC3D + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CULL_TASK, "aabbMax", "L" + VEC3D + ";"));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, OCCL, "isAABBVisible", "(L" + VEC3D + ";L" + VEC3D + ";L" + VEC3D + ";)Z", true));
            LabelNode pushTrue = new LabelNode(), doneVis = new LabelNode();
            il.add(new JumpInsnNode(IFEQ, pushTrue));
            il.add(new InsnNode(ICONST_0));
            il.add(new JumpInsnNode(GOTO, doneVis));
            il.add(pushTrue);
            il.add(new FrameNode(F_NEW, 7, new Object[]{CULL_TASK, CULLABLE, VEC3, VEC3D, VEC3, AABB, VEC3}, 1, new Object[]{CULLABLE}));
            il.add(new InsnNode(ICONST_1));
            il.add(doneVis);
            il.add(new FrameNode(F_NEW, 7, new Object[]{CULL_TASK, CULLABLE, VEC3, VEC3D, VEC3, AABB, VEC3}, 2, new Object[]{CULLABLE, INTEGER}));
            il.add(new MethodInsnNode(INVOKEINTERFACE, CULLABLE, "setCulled", "(Z)V", true));
            il.add(new InsnNode(RETURN));

            il.add(setUn);
            il.add(new FrameNode(F_NEW, 4, new Object[]{CULL_TASK, CULLABLE, VEC3, VEC3D}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, CULLABLE, "setCulled", "(Z)V", true));
            il.add(ret);
            il.add(new FrameNode(F_NEW, 4, new Object[]{CULL_TASK, CULLABLE, VEC3, VEC3D}, 0, new Object[]{}));
            il.add(new InsnNode(RETURN));
            me.instructions = il;
        }
        cn.methods.add(me);

        // Add helper oalgo$cullBlockEntity(Cullable c, Vec3 cameraMC, Vec3d camera)
        MethodNode mbe = new MethodNode(ACC_PRIVATE, hBe, hBeDesc, null, null);
        {
            InsnList il = new InsnList();
            LabelNode ret = new LabelNode();
            LabelNode checkForced = new LabelNode();
            LabelNode setUn = new LabelNode();
            // locals: 0=this, 1=c, 2=cameraMC, 3=camera, 4=pos, 5=bb
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, ret));
            il.add(new FieldInsnNode(GETSTATIC, ECMB, "instance", "L" + ECMB + ";"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ECMB, "isBlockEntityDynamicWhitelisted", "(L" + CULLABLE + ";)Z", false));
            il.add(new JumpInsnNode(IFEQ, checkForced));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, CULLABLE, "setCulled", "(Z)V", true));
            il.add(new InsnNode(RETURN));

            il.add(checkForced);
            il.add(new FrameNode(F_NEW, 4, new Object[]{CULL_TASK, CULLABLE, VEC3, VEC3D}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, CULLABLE, "isForcedVisible", "()Z", true));
            il.add(new JumpInsnNode(IFNE, ret));

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, CULLABLE, "getEc$PBlockPos", "()L" + BP + ";", true));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new JumpInsnNode(IFNULL, ret));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new LdcInsnNode(64.0d));
            il.add(new MethodInsnNode(INVOKESTATIC, CULL_TASK, "closerThan", "(L" + BP + ";L" + POS + ";D)Z", false));
            il.add(new JumpInsnNode(IFEQ, ret));

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, CULLABLE, "getEc$BoundingBox", "()L" + AABB + ";", true));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new JumpInsnNode(IFNULL, setUn));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, AABB, "getXsize", "()D", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CULL_TASK, "hitboxLimit", "I"));
            il.add(new InsnNode(I2D));
            il.add(new InsnNode(DCMPL));
            il.add(new JumpInsnNode(IFGT, setUn));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, AABB, "getYsize", "()D", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CULL_TASK, "hitboxLimit", "I"));
            il.add(new InsnNode(I2D));
            il.add(new InsnNode(DCMPL));
            il.add(new JumpInsnNode(IFGT, setUn));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, AABB, "getZsize", "()D", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CULL_TASK, "hitboxLimit", "I"));
            il.add(new InsnNode(I2D));
            il.add(new InsnNode(DCMPL));
            il.add(new JumpInsnNode(IFGT, setUn));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CULL_TASK, "aabbMin", "L" + VEC3D + ";"));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new FieldInsnNode(GETFIELD, AABB, "minX", "D"));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new FieldInsnNode(GETFIELD, AABB, "minY", "D"));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new FieldInsnNode(GETFIELD, AABB, "minZ", "D"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, VEC3D, "set", "(DDD)V", false));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CULL_TASK, "aabbMax", "L" + VEC3D + ";"));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new FieldInsnNode(GETFIELD, AABB, "maxX", "D"));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new FieldInsnNode(GETFIELD, AABB, "maxY", "D"));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new FieldInsnNode(GETFIELD, AABB, "maxZ", "D"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, VEC3D, "set", "(DDD)V", false));

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CULL_TASK, "culling", "L" + OCCL + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CULL_TASK, "aabbMin", "L" + VEC3D + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CULL_TASK, "aabbMax", "L" + VEC3D + ";"));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, OCCL, "isAABBVisible", "(L" + VEC3D + ";L" + VEC3D + ";L" + VEC3D + ";)Z", true));
            LabelNode pushTrue = new LabelNode(), doneVis = new LabelNode();
            il.add(new JumpInsnNode(IFEQ, pushTrue));
            il.add(new InsnNode(ICONST_0));
            il.add(new JumpInsnNode(GOTO, doneVis));
            il.add(pushTrue);
            il.add(new FrameNode(F_NEW, 6, new Object[]{CULL_TASK, CULLABLE, VEC3, VEC3D, BP, AABB}, 1, new Object[]{CULLABLE}));
            il.add(new InsnNode(ICONST_1));
            il.add(doneVis);
            il.add(new FrameNode(F_NEW, 6, new Object[]{CULL_TASK, CULLABLE, VEC3, VEC3D, BP, AABB}, 2, new Object[]{CULLABLE, INTEGER}));
            il.add(new MethodInsnNode(INVOKEINTERFACE, CULLABLE, "setCulled", "(Z)V", true));
            il.add(new InsnNode(RETURN));

            il.add(setUn);
            il.add(new FrameNode(F_NEW, 5, new Object[]{CULL_TASK, CULLABLE, VEC3, VEC3D, BP}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, CULLABLE, "setCulled", "(Z)V", true));
            il.add(ret);
            il.add(new FrameNode(F_NEW, 4, new Object[]{CULL_TASK, CULLABLE, VEC3, VEC3D}, 0, new Object[]{}));
            il.add(new InsnNode(RETURN));
            mbe.instructions = il;
        }
        cn.methods.add(mbe);

        // Replace bodies of cullEntities and cullBlockEntities with clean loops calling helpers
        replaceCullLoop(cullEntities, "disableEntityCulling", "entitiesForRendering", hEnt, hEntDesc);
        replaceCullLoop(cullBlockEntities, "disableBlockEntityCulling", "blockEntities", hBe, hBeDesc);
        return new int[]{1, 0};
    }

    static void replaceCullLoop(MethodNode mn, String disableField, String listField, String helperName, String helperDesc) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = new InsnList();
        LabelNode done = new LabelNode();
        LabelNode loop = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, CULL_TASK, disableField, "Z"));
        il.add(new JumpInsnNode(IFNE, done));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, CULL_TASK, listField, "Ljava/util/List;"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(loop);
        il.add(new FrameNode(F_NEW, 4, new Object[]{CULL_TASK, VEC3, VEC3D, "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, done));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, CULLABLE));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new JumpInsnNode(IFNULL, done));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CULL_TASK, helperName, helperDesc, false));
        il.add(new JumpInsnNode(GOTO, loop));
        il.add(done);
        il.add(new FrameNode(F_NEW, 3, new Object[]{CULL_TASK, VEC3, VEC3D}, 0, new Object[]{}));
        il.add(new InsnNode(RETURN));
        mn.instructions = il;
    }

    // --- 2. SkinUtil: close Resource.open() InputStream ---
    static int[] patchSkinUtil(ClassNode cn, boolean apply) {
        String hName = "oalgo$readAndClose";
        String hDesc = "(L" + RESOURCE + ";)L" + NATIVE_IMAGE + ";";
        boolean already = hasMethod(cn, hName, hDesc);
        MethodNode mn = findMethod(cn, "getTexture", "(Lnet/minecraft/resources/Identifier;Lcom/mojang/authlib/GameProfile;Ldev/tr7zw/skinlayers/accessor/SkullSettings;)Ldev/tr7zw/skinlayers/SkinUtil$TextureRepsonse;");
        AbstractInsnNode openCall = null, readCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && RESOURCE.equals(mi.owner) && "open".equals(mi.name) && "()Ljava/io/InputStream;".equals(mi.desc)) {
                AbstractInsnNode nxt = nextReal(mi);
                if (nxt instanceof MethodInsnNode mr && NATIVE_IMAGE.equals(mr.owner) && "read".equals(mr.name) && ("(Ljava/io/InputStream;)L" + NATIVE_IMAGE + ";").equals(mr.desc)) {
                    openCall = mi;
                    readCall = mr;
                    break;
                }
            }
        }
        if (openCall == null) {
            if (already) return new int[]{0, 1};
            throw new IllegalStateException("MISMATCH: SkinUtil.getTexture Resource.open/NativeImage.read not found");
        }
        if (!apply) return new int[]{1, 0};

        mn.instructions.set(openCall, new MethodInsnNode(INVOKESTATIC, SKIN_UTIL, hName, hDesc, false));
        mn.instructions.remove(readCall);
        if (!already) {
            MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC, hName, hDesc, null, new String[]{"java/io/IOException"});
            InsnList il = new InsnList();
            LabelNode tStart = new LabelNode(), tEnd = new LabelNode(), tCatch = new LabelNode(), tDone = new LabelNode();
            LabelNode skipClose = new LabelNode(), retNull = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, RESOURCE, "open", "()Ljava/io/InputStream;", false));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(tStart);
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESTATIC, NATIVE_IMAGE, "read", "(Ljava/io/InputStream;)L" + NATIVE_IMAGE + ";", false));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(tEnd);
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, tDone));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/InputStream", "close", "()V", false));
            il.add(tDone);
            il.add(new FrameNode(F_NEW, 3, new Object[]{RESOURCE, "java/io/InputStream", NATIVE_IMAGE}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ARETURN));
            il.add(tCatch);
            il.add(new FrameNode(F_NEW, 2, new Object[]{RESOURCE, "java/io/InputStream"}, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, skipClose));
            LabelNode cStart = new LabelNode(), cEnd = new LabelNode(), cCatch = new LabelNode();
            il.add(cStart);
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/InputStream", "close", "()V", false));
            il.add(cEnd);
            il.add(new JumpInsnNode(GOTO, skipClose));
            il.add(cCatch);
            il.add(new FrameNode(F_NEW, 4, new Object[]{RESOURCE, "java/io/InputStream", TOP, "java/lang/Throwable"}, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Throwable", "addSuppressed", "(Ljava/lang/Throwable;)V", false));
            il.add(skipClose);
            il.add(new FrameNode(F_NEW, 4, new Object[]{RESOURCE, "java/io/InputStream", TOP, "java/lang/Throwable"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(ATHROW));
            h.instructions = il;
            h.tryCatchBlocks.add(new TryCatchBlockNode(tStart, tEnd, tCatch, null));
            h.tryCatchBlocks.add(new TryCatchBlockNode(cStart, cEnd, cCatch, "java/lang/Throwable"));
            cn.methods.add(h);
        }
        return new int[]{1, 0};
    }

    // --- 3. WText: SDL3 button == 1 & ClickableStyleFinder on own line ---
    static int[] patchWText(ClassNode cn, boolean apply) {
        int pending = 0, already = 0;
        MethodNode onClick = findMethod(cn, "onClick", "(III)Ldev/tr7zw/trender/gui/widget/data/InputResult;");
        AbstractInsnNode first = nextReal(onClick.instructions.getFirst() != null && onClick.instructions.getFirst().getOpcode() >= 0
            ? onClick.instructions.getFirst().getPrevious() : onClick.instructions.getFirst());
        if (first == null) first = onClick.instructions.getFirst();
        while (first != null && first.getOpcode() < 0) first = first.getNext();
        if (first instanceof VarInsnNode v && v.getOpcode() == ILOAD && v.var == 3) {
            AbstractInsnNode n1 = nextReal(v);
            if (n1 instanceof JumpInsnNode j && j.getOpcode() == IFEQ) {
                pending++;
                if (apply) {
                    onClick.instructions.insert(v, new InsnNode(ICONST_1));
                    onClick.instructions.set(j, new JumpInsnNode(IF_ICMPEQ, j.label));
                }
            } else if (n1 != null && n1.getOpcode() == ICONST_1 && nextReal(n1) instanceof JumpInsnNode j2 && j2.getOpcode() == IF_ICMPEQ) {
                already++;
            } else {
                throw new IllegalStateException("MISMATCH: WText.onClick unexpected button check");
            }
        } else {
            throw new IllegalStateException("MISMATCH: WText.onClick unexpected start");
        }

        MethodNode getStyle = findMethod(cn, "getTextStyleAt", "(II)L" + STYLE + ";");
        boolean hasChat = false, hasAccept = false;
        for (AbstractInsnNode n = getStyle.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "captureClickableText".equals(mi.name)) hasChat = true;
            if (n instanceof MethodInsnNode mi && FINDER.equals(mi.owner) && "accept".equals(mi.name)) hasAccept = true;
        }
        if (hasChat) {
            pending++;
            if (apply) {
                getStyle.instructions.clear();
                getStyle.tryCatchBlocks.clear();
                getStyle.localVariables = null;
                InsnList il = new InsnList();
                LabelNode retNull = new LabelNode();
                // locals: 0=this, 1=x, 2=y, 3=font, 4=yOffset, 5=lineIndex, 6=line, 7=xOffset, 8=finder
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new FieldInsnNode(GETFIELD, WTEXT, "wrappedLines", "Ljava/util/List;"));
                il.add(new JumpInsnNode(IFNULL, retNull));
                il.add(new MethodInsnNode(INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
                il.add(new FieldInsnNode(GETFIELD, MC, "font", "L" + FONT + ";"));
                il.add(new VarInsnNode(ASTORE, 3));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new FieldInsnNode(GETFIELD, WTEXT, "verticalAlignment", "L" + VALIGN + ";"));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, WTEXT, "getHeight", "()I", false));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new FieldInsnNode(GETFIELD, WTEXT, "wrappedLines", "Ljava/util/List;"));
                il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                il.add(new MethodInsnNode(INVOKESTATIC, TALIGN, "getTextOffsetY", "(L" + VALIGN + ";II)I", false));
                il.add(new VarInsnNode(ISTORE, 4));
                il.add(new VarInsnNode(ILOAD, 2));
                il.add(new VarInsnNode(ILOAD, 4));
                il.add(new InsnNode(ISUB));
                il.add(new IntInsnNode(BIPUSH, 9));
                il.add(new InsnNode(IDIV));
                il.add(new VarInsnNode(ISTORE, 5));
                il.add(new VarInsnNode(ILOAD, 5));
                il.add(new JumpInsnNode(IFLT, retNull));
                il.add(new VarInsnNode(ILOAD, 5));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new FieldInsnNode(GETFIELD, WTEXT, "wrappedLines", "Ljava/util/List;"));
                il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                il.add(new JumpInsnNode(IF_ICMPGE, retNull));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new FieldInsnNode(GETFIELD, WTEXT, "wrappedLines", "Ljava/util/List;"));
                il.add(new VarInsnNode(ILOAD, 5));
                il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                il.add(new TypeInsnNode(CHECKCAST, FCS));
                il.add(new VarInsnNode(ASTORE, 6));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new FieldInsnNode(GETFIELD, WTEXT, "horizontalAlignment", "L" + HALIGN + ";"));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, WTEXT, "getWidth", "()I", false));
                il.add(new VarInsnNode(ALOAD, 6));
                il.add(new MethodInsnNode(INVOKESTATIC, TALIGN, "getTextOffsetX", "(L" + HALIGN + ";IL" + FCS + ";)I", false));
                il.add(new VarInsnNode(ISTORE, 7));
                il.add(new TypeInsnNode(NEW, FINDER));
                il.add(new InsnNode(DUP));
                il.add(new VarInsnNode(ALOAD, 3));
                il.add(new VarInsnNode(ILOAD, 1));
                il.add(new VarInsnNode(ILOAD, 2));
                il.add(new MethodInsnNode(INVOKESPECIAL, FINDER, "<init>", "(L" + FONT + ";II)V", false));
                il.add(new VarInsnNode(ASTORE, 8));
                il.add(new VarInsnNode(ALOAD, 8));
                il.add(new VarInsnNode(ILOAD, 7));
                il.add(new VarInsnNode(ILOAD, 4));
                il.add(new VarInsnNode(ILOAD, 5));
                il.add(new IntInsnNode(BIPUSH, 9));
                il.add(new InsnNode(IMUL));
                il.add(new InsnNode(IADD));
                il.add(new VarInsnNode(ALOAD, 6));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, FINDER, "accept", "(IIL" + FCS + ";)V", false));
                il.add(new VarInsnNode(ALOAD, 8));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, FINDER, "result", "()L" + STYLE + ";", false));
                il.add(new InsnNode(ARETURN));
                il.add(retNull);
                il.add(new FrameNode(F_NEW, 3, new Object[]{WTEXT, INTEGER, INTEGER}, 0, new Object[]{}));
                il.add(new InsnNode(ACONST_NULL));
                il.add(new InsnNode(ARETURN));
                getStyle.instructions = il;
            }
        } else if (hasAccept) {
            already++;
        } else {
            throw new IllegalStateException("MISMATCH: WText.getTextStyleAt unexpected body");
        }
        return new int[]{pending, already};
    }

    // --- 4. WLabel: ClickableStyleFinder on own text ---
    static int[] patchWLabel(ClassNode cn, boolean apply) {
        MethodNode getStyle = findMethod(cn, "getTextStyleAt", "(II)L" + STYLE + ";");
        boolean hasChat = false, hasAccept = false;
        for (AbstractInsnNode n = getStyle.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "captureClickableText".equals(mi.name)) hasChat = true;
            if (n instanceof MethodInsnNode mi && FINDER.equals(mi.owner) && "accept".equals(mi.name)) hasAccept = true;
        }
        if (hasChat) {
            if (!apply) return new int[]{1, 0};
            getStyle.instructions.clear();
            getStyle.tryCatchBlocks.clear();
            getStyle.localVariables = null;
            InsnList il = new InsnList();
            LabelNode retNull = new LabelNode();
            // locals: 0=this, 1=x, 2=y, 3=line, 4=xOffset, 5=yOffset, 6=finder
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, WLABEL, "isWithinBounds", "(II)Z", false));
            il.add(new JumpInsnNode(IFEQ, retNull));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, WLABEL, "text", "L" + COMP + ";"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, COMP, "getVisualOrderText", "()L" + FCS + ";", true));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, WLABEL, "horizontalAlignment", "L" + HALIGN + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, WLABEL, "getWidth", "()I", false));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKESTATIC, TALIGN, "getTextOffsetX", "(L" + HALIGN + ";IL" + FCS + ";)I", false));
            il.add(new VarInsnNode(ISTORE, 4));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, WLABEL, "verticalAlignment", "L" + VALIGN + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, WLABEL, "getHeight", "()I", false));
            il.add(new InsnNode(ICONST_1));
            il.add(new MethodInsnNode(INVOKESTATIC, TALIGN, "getTextOffsetY", "(L" + VALIGN + ";II)I", false));
            il.add(new VarInsnNode(ISTORE, 5));
            il.add(new TypeInsnNode(NEW, FINDER));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
            il.add(new FieldInsnNode(GETFIELD, MC, "font", "L" + FONT + ";"));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new MethodInsnNode(INVOKESPECIAL, FINDER, "<init>", "(L" + FONT + ";II)V", false));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FINDER, "accept", "(IIL" + FCS + ";)V", false));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FINDER, "result", "()L" + STYLE + ";", false));
            il.add(new InsnNode(ARETURN));
            il.add(retNull);
            il.add(new FrameNode(F_NEW, 3, new Object[]{WLABEL, INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));
            getStyle.instructions = il;
            return new int[]{1, 0};
        } else if (hasAccept) {
            return new int[]{0, 1};
        }
        throw new IllegalStateException("MISMATCH: WLabel.getTextStyleAt unexpected body");
    }

    // --- 5. WScrollPanel: hasHorizontalScrollbar uses scrollingHorizontally ---
    static int[] patchWScrollPanel(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "hasHorizontalScrollbar", "()Z");
        int pending = 0, already = 0;
        int seenHoriz = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && f.getOpcode() == GETFIELD && WSCROLL.equals(f.owner)) {
                if ("scrollingVertically".equals(f.name)) {
                    pending++;
                    if (apply) f.name = "scrollingHorizontally";
                } else if ("scrollingHorizontally".equals(f.name)) {
                    seenHoriz++;
                }
            }
        }
        if (pending == 0) {
            if (seenHoriz == 2) already = 1;
            else throw new IllegalStateException("MISMATCH: WScrollPanel.hasHorizontalScrollbar seenHoriz=" + seenHoriz);
        }
        return new int[]{pending, already};
    }

    // --- 6. WTextField: getCaretPosition returns string.length() + scrollOffset ---
    static int[] patchWTextField(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "getCaretPosition", "(I)I");
        AbstractInsnNode retNode = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == IRETURN) retNode = n;
        }
        if (retNode == null) throw new IllegalStateException("MISMATCH: WTextField.getCaretPosition no IRETURN");
        AbstractInsnNode p1 = prevReal(retNode);
        if (p1 instanceof MethodInsnNode mi && "java/lang/String".equals(mi.owner) && "length".equals(mi.name)) {
            if (!apply) return new int[]{1, 0};
            InsnList add = new InsnList();
            add.add(new VarInsnNode(ALOAD, 0));
            add.add(new FieldInsnNode(GETFIELD, WTFIELD, "scrollOffset", "I"));
            add.add(new InsnNode(IADD));
            mn.instructions.insertBefore(retNode, add);
            return new int[]{1, 0};
        } else if (p1 != null && p1.getOpcode() == IADD && prevReal(p1) instanceof FieldInsnNode f && "scrollOffset".equals(f.name)) {
            return new int[]{0, 1};
        }
        throw new IllegalStateException("MISMATCH: WTextField.getCaretPosition unexpected tail");
    }

    // --- 7. Scissors: enableScissor/disableScissor on push/pop ---
    static int[] patchScissors(ClassNode cn, boolean apply) {
        int pending = 0, already = 0;
        MethodNode push = findMethod(cn, "push", "(L" + RCTX + ";IIII)L" + SCISSORS_FRAME + ";");
        boolean pushHas = false;
        MethodInsnNode pushFlush = null;
        for (AbstractInsnNode n = push.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && GGX.equals(mi.owner) && "enableScissor".equals(mi.name)) pushHas = true;
            if (n instanceof MethodInsnNode mi && RCTX.equals(mi.owner) && "flush".equals(mi.name)) pushFlush = mi;
        }
        if (!pushHas) {
            if (pushFlush == null) throw new IllegalStateException("MISMATCH: Scissors.push missing flush()");
            pending++;
            if (apply) {
                InsnList il = new InsnList();
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, RCTX, "getGuiGraphics", "()L" + GGX + ";", false));
                il.add(new VarInsnNode(ILOAD, 1));
                il.add(new VarInsnNode(ILOAD, 2));
                il.add(new VarInsnNode(ILOAD, 1));
                il.add(new VarInsnNode(ILOAD, 3));
                il.add(new InsnNode(IADD));
                il.add(new VarInsnNode(ILOAD, 2));
                il.add(new VarInsnNode(ILOAD, 4));
                il.add(new InsnNode(IADD));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, GGX, "enableScissor", "(IIII)V", false));
                push.instructions.insert(pushFlush, il);
            }
        } else {
            already++;
        }

        MethodNode pop = findMethod(cn, "pop", "()V");
        boolean popHas = false;
        MethodInsnNode popFlush = null;
        for (AbstractInsnNode n = pop.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && GGX.equals(mi.owner) && "disableScissor".equals(mi.name)) popHas = true;
            if (n instanceof MethodInsnNode mi && RCTX.equals(mi.owner) && "flush".equals(mi.name)) popFlush = mi;
        }
        if (!popHas) {
            if (popFlush == null) throw new IllegalStateException("MISMATCH: Scissors.pop missing flush()");
            pending++;
            if (apply) {
                InsnList il = new InsnList();
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new FieldInsnNode(GETFIELD, SCISSORS_FRAME, "context", "L" + RCTX + ";"));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, RCTX, "getGuiGraphics", "()L" + GGX + ";", false));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, GGX, "disableScissor", "()V", false));
                pop.instructions.insert(popFlush, il);
            }
        } else {
            already++;
        }
        return new int[]{pending, already};
    }

    // --- 8. Scissors$Frame: peekLast() -> peekFirst() ---
    static int[] patchScissorsFrame(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "close", "()V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/ArrayDeque".equals(mi.owner)) {
                if ("peekLast".equals(mi.name)) {
                    if (apply) mi.name = "peekFirst";
                    return new int[]{1, 0};
                } else if ("peekFirst".equals(mi.name)) {
                    return new int[]{0, 1};
                }
            }
        }
        throw new IllegalStateException("MISMATCH: Scissors$Frame.close peekLast/peekFirst not found");
    }

    // --- 9. MixinIdentifier: HashSet -> ConcurrentHashMap.newKeySet() ---
    static int[] patchMixinIdentifier(ClassNode cn, boolean apply) {
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == NEW && "java/util/HashSet".equals(ti.desc)) {
                AbstractInsnNode d = nextReal(ti);
                AbstractInsnNode init = d != null ? nextReal(d) : null;
                if (d != null && d.getOpcode() == DUP && init instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKESPECIAL && "java/util/HashSet".equals(mi.owner) && "<init>".equals(mi.name)) {
                    if (!apply) return new int[]{1, 0};
                    clinit.instructions.set(ti, new MethodInsnNode(INVOKESTATIC, "java/util/concurrent/ConcurrentHashMap",
                        "newKeySet", "()Ljava/util/concurrent/ConcurrentHashMap$KeySetView;", false));
                    clinit.instructions.remove(d);
                    clinit.instructions.remove(init);
                    return new int[]{1, 0};
                }
            } else if (n instanceof MethodInsnNode mi && "java/util/concurrent/ConcurrentHashMap".equals(mi.owner) && "newKeySet".equals(mi.name)) {
                return new int[]{0, 1};
            }
        }
        throw new IllegalStateException("MISMATCH: MixinIdentifier.<clinit> HashSet/newKeySet not found");
    }

    // --- 10. HttpURLConnection timeouts for SimpleAudioFactory & WebUtils ---
    static int[] patchHttpTimeouts(ClassNode cn, String methodName, String methodDesc, int expected, boolean apply) {
        MethodNode mn = findMethod(cn, methodName, methodDesc);
        int pending = 0, already = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == CHECKCAST && HTTP.equals(ti.desc)) {
                AbstractInsnNode st = nextReal(ti);
                if (st instanceof VarInsnNode vi && vi.getOpcode() == ASTORE) {
                    AbstractInsnNode nxt = nextReal(vi);
                    if (nxt instanceof VarInsnNode lv && lv.getOpcode() == ALOAD && lv.var == vi.var) {
                        AbstractInsnNode p = nextReal(lv);
                        AbstractInsnNode call = p != null ? nextReal(p) : null;
                        if (call instanceof MethodInsnNode mi && HTTP.equals(mi.owner) && "setConnectTimeout".equals(mi.name)) {
                            already++;
                            continue;
                        }
                    }
                    pending++;
                    if (apply) {
                        InsnList il = new InsnList();
                        il.add(new VarInsnNode(ALOAD, vi.var));
                        il.add(new IntInsnNode(SIPUSH, 10000));
                        il.add(new MethodInsnNode(INVOKEVIRTUAL, HTTP, "setConnectTimeout", "(I)V", false));
                        il.add(new VarInsnNode(ALOAD, vi.var));
                        il.add(new IntInsnNode(SIPUSH, 15000));
                        il.add(new MethodInsnNode(INVOKEVIRTUAL, HTTP, "setReadTimeout", "(I)V", false));
                        mn.instructions.insert(vi, il);
                    }
                }
            }
        }
        if (pending + already != expected) {
            throw new IllegalStateException("MISMATCH: " + cn.name + "." + methodName + " found " + (pending + already) + " HttpURLConnection sites, expected " + expected);
        }
        return new int[]{pending, already};
    }

    // --- 11. Remap missing commons-compress ZipFile/ZipArchiveEntry -> java.util.zip ---
    static byte[] remapCommonsCompressZip(byte[] raw, boolean apply, int[] counts, String clsName) {
        ClassReader cr = new ClassReader(raw);
        final boolean[] usesCc = {false};
        final boolean[] usesJdk = {false};
        Remapper scan = new Remapper() {
            @Override
            public String map(String internalName) {
                if (CC_ZIP.equals(internalName) || CC_ENTRY.equals(internalName)) usesCc[0] = true;
                if (JDK_ZIP.equals(internalName) || JDK_ENTRY.equals(internalName)) usesJdk[0] = true;
                return internalName;
            }
        };
        cr.accept(new ClassRemapper(new ClassNode(), scan), 0);
        if (!usesCc[0]) {
            if (usesJdk[0]) {
                counts[1] += 1;
                return raw;
            }
            throw new IllegalStateException("MISMATCH: " + clsName + " references neither commons-compress nor java.util.zip");
        }
        counts[0] += 1;
        if (!apply) return raw;

        Remapper remapper = new Remapper() {
            @Override
            public String map(String internalName) {
                if (CC_ZIP.equals(internalName)) return JDK_ZIP;
                if (CC_ENTRY.equals(internalName)) return JDK_ENTRY;
                return internalName;
            }

            @Override
            public String mapMethodName(String owner, String name, String descriptor) {
                if (CC_ZIP.equals(owner) && "getEntries".equals(name) && "()Ljava/util/Enumeration;".equals(descriptor)) {
                    return "entries";
                }
                return name;
            }
        };
        ClassWriter cw = new ClassWriter(0);
        cr.accept(new ClassRemapper(cw, remapper), 0);
        byte[] out = cw.toByteArray();
        verify(out, clsName);
        return out;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        String suite = args[1];
        Path inDir = Path.of(args[2]);
        Path outDir = Path.of(args[3]);
        boolean apply = "--apply".equals(mode);
        Files.createDirectories(outDir);

        int totalPending = 0, totalAlready = 0;
        Map<String, int[]> results = new LinkedHashMap<>();

        if ("tr7zw_outer".equals(suite)) {
            ClassNode ct = readClass(Files.readAllBytes(inDir.resolve(CULL_TASK + ".class")));
            int[] r1 = patchCullTask(ct, apply);
            results.put(CULL_TASK + ".class", r1);
            if (apply && r1[0] > 0) writeOut(outDir, CULL_TASK + ".class", writeClass(ct));

            ClassNode su = readClass(Files.readAllBytes(inDir.resolve(SKIN_UTIL + ".class")));
            int[] r2 = patchSkinUtil(su, apply);
            results.put(SKIN_UTIL + ".class", r2);
            if (apply && r2[0] > 0) writeOut(outDir, SKIN_UTIL + ".class", writeClass(su));
        } else if ("trender".equals(suite)) {
            String[] cls = {WTEXT, WLABEL, WSCROLL, WTFIELD, SCISSORS, SCISSORS_FRAME};
            for (String c : cls) {
                ClassNode cn = readClass(Files.readAllBytes(inDir.resolve(c + ".class")));
                int[] r = switch (c) {
                    case WTEXT -> patchWText(cn, apply);
                    case WLABEL -> patchWLabel(cn, apply);
                    case WSCROLL -> patchWScrollPanel(cn, apply);
                    case WTFIELD -> patchWTextField(cn, apply);
                    case SCISSORS -> patchScissors(cn, apply);
                    case SCISSORS_FRAME -> patchScissorsFrame(cn, apply);
                    default -> throw new IllegalStateException(c);
                };
                results.put(c + ".class", r);
                if (apply && r[0] > 0) writeOut(outDir, c + ".class", writeClass(cn));
            }
        } else if ("etf".equals(suite)) {
            ClassNode cn = readClass(Files.readAllBytes(inDir.resolve(MIXIN_ID + ".class")));
            int[] r = patchMixinIdentifier(cn, apply);
            results.put(MIXIN_ID + ".class", r);
            if (apply && r[0] > 0) writeOut(outDir, MIXIN_ID + ".class", writeClass(cn));
        } else if ("fancymenu".equals(suite)) {
            ClassNode sa = readClass(Files.readAllBytes(inDir.resolve(SIMPLE_AUDIO + ".class")));
            int[] r1 = patchHttpTimeouts(sa, "openWebResourceStream", "(Ljava/lang/String;)Ljava/io/InputStream;", 1, apply);
            results.put(SIMPLE_AUDIO + ".class", r1);
            if (apply && r1[0] > 0) writeOut(outDir, SIMPLE_AUDIO + ".class", writeClass(sa));

            ClassNode wu = readClass(Files.readAllBytes(inDir.resolve(WEB_UTILS + ".class")));
            int[] r2 = patchHttpTimeouts(wu, "isValidUrl", "(Ljava/lang/String;)Z", 2, apply);
            results.put(WEB_UTILS + ".class", r2);
            if (apply && r2[0] > 0) writeOut(outDir, WEB_UTILS + ".class", writeClass(wu));

            for (String zc : new String[]{RELEASABLE_ZIP, AFMA_DECODER, FMA_DECODER}) {
                byte[] zRaw = Files.readAllBytes(inDir.resolve(zc + ".class"));
                int[] rz = new int[]{0, 0};
                byte[] zOut = remapCommonsCompressZip(zRaw, apply, rz, zc);
                results.put(zc + ".class", rz);
                if (apply && rz[0] > 0) writeOut(outDir, zc + ".class", zOut);
            }
        } else {
            throw new IllegalArgumentException("Unknown suite: " + suite);
        }

        for (int[] r : results.values()) {
            totalPending += r[0];
            totalAlready += r[1];
        }
        System.out.println(suite + " pending=" + totalPending + " already=" + totalAlready);
        if ("--check".equals(mode)) {
            System.exit(totalPending == 0 ? 0 : 1);
        }
    }

    static void writeOut(Path outDir, String rel, byte[] data) throws IOException {
        Path dst = outDir.resolve(rel);
        Files.createDirectories(dst.getParent());
        Files.write(dst, data);
    }
}
"""


def detect_suite(jar_path: Path) -> str:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
    if TRENDER_JIJ_ENTRY in names and all(t in names for t in TR7ZW_OUTER_TARGETS):
        return "tr7zw"
    if all(t in names for t in ETF_TARGETS):
        return "etf"
    if all(t in names for t in FM_TARGETS):
        return "fancymenu"
    raise ValueError(f"Unrecognized JAR for Slice 11 patcher: {jar_path}")


def _run_java_suite(javac: str, java: str, asm_cp: str, work: Path, suite: str, mode: str,
                    entries: dict[str, bytes]) -> tuple[int, str, dict[str, bytes]]:
    in_dir = work / f"in_{suite}"
    out_dir = work / f"out_{suite}"
    if in_dir.exists():
        shutil.rmtree(in_dir)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    in_dir.mkdir(parents=True)
    out_dir.mkdir(parents=True)
    for rel, raw in entries.items():
        dst = in_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(raw)
    proc = subprocess.run(
        [java, "-cp", f"{work}{os.pathsep}{asm_cp}", "PatchSlice11", mode, suite, str(in_dir), str(out_dir)],
        capture_output=True,
        text=True,
    )
    msg = (proc.stdout + proc.stderr).strip()
    repls: dict[str, bytes] = {}
    if proc.returncode == 0 and mode == "--apply":
        for p in sorted(out_dir.rglob("*.class")):
            repls[p.relative_to(out_dir).as_posix()] = p.read_bytes()
    return proc.returncode, msg, repls


def _repack_zip_bytes(raw: bytes, repls: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw), "r") as zin, zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
        seen: set[str] = set()
        for info in zin.infolist():
            if is_signature_entry(info.filename):
                continue
            if info.filename in seen:
                raise ValueError(f"Duplicate entry in nested JAR: {info.filename}")
            seen.add(info.filename)
            data = repls.get(info.filename)
            dt = FIXED_ZIP_TIME if data is not None else info.date_time
            if data is None:
                data = zin.read(info.filename)
            out_info = zipfile.ZipInfo(info.filename, date_time=dt)
            out_info.external_attr = info.external_attr
            out_info.internal_attr = info.internal_attr
            out_info.create_system = info.create_system
            out_info.comment = info.comment
            out_info.extra = b""
            ctype = zipfile.ZIP_STORED if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
            out_info.compress_type = ctype
            if ctype == zipfile.ZIP_STORED:
                out_info.file_size = len(data)
                out_info.compress_size = len(data)
                out_info.CRC = zlib.crc32(data) & 0xFFFFFFFF
                zout.writestr(out_info, data, compress_type=ctype)
            else:
                zout.writestr(out_info, data, compress_type=ctype, compresslevel=6)
    out = buf.getvalue()
    with zipfile.ZipFile(io.BytesIO(out), "r") as zchk:
        bad = zchk.testzip()
        if bad is not None:
            raise RuntimeError(f"Corrupt nested JAR entry: {bad}")
        names = zchk.namelist()
        if len(names) != len(set(names)):
            raise RuntimeError("Duplicate entries in repacked nested JAR")
    return out


def _rewrite_jar(jar_path: Path, repls: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                if info.filename in seen:
                    raise ValueError(f"Duplicate entry in {jar_path.name}: {info.filename}")
                seen.add(info.filename)
                data = repls.get(info.filename)
                dt = FIXED_ZIP_TIME if data is not None else info.date_time
                if data is None:
                    data = zin.read(info.filename)
                out_info = zipfile.ZipInfo(info.filename, date_time=dt)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = b""
                is_jij = info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")
                ctype = zipfile.ZIP_STORED if (is_jij or info.is_dir() or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
                out_info.compress_type = ctype
                if ctype == zipfile.ZIP_STORED:
                    out_info.file_size = len(data)
                    out_info.compress_size = len(data)
                    out_info.CRC = zlib.crc32(data) & 0xFFFFFFFF
                    zout.writestr(out_info, data, compress_type=ctype)
                else:
                    zout.writestr(out_info, data, compress_type=ctype, compresslevel=6)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def process_jar(jar_path: Path, mode: str, asm_dir: str | None = None) -> tuple[int, str]:
    suite = detect_suite(jar_path)
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory(prefix="patch_s11_") as td:
        work = Path(td)
        src = work / "PatchSlice11.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        subprocess.run([javac, "-cp", asm_cp, "-d", str(work), str(src)], check=True)

        msgs: list[str] = []
        outer_repls: dict[str, bytes] = {}
        rc_max = 0

        with zipfile.ZipFile(jar_path, "r") as zf:
            if suite == "tr7zw":
                outer_in = {t: zf.read(t) for t in TR7ZW_OUTER_TARGETS}
                rc1, m1, r1 = _run_java_suite(javac, java, asm_cp, work, "tr7zw_outer", mode, outer_in)
                msgs.append(m1)
                rc_max = max(rc_max, rc1)
                outer_repls.update(r1)

                jij_raw = zf.read(TRENDER_JIJ_ENTRY)
                with zipfile.ZipFile(io.BytesIO(jij_raw), "r") as jz:
                    tr_in = {t: jz.read(t) for t in TRENDER_TARGETS}
                rc2, m2, r2 = _run_java_suite(javac, java, asm_cp, work, "trender", mode, tr_in)
                msgs.append(m2)
                rc_max = max(rc_max, rc2)
                if mode == "--apply" and r2:
                    outer_repls[TRENDER_JIJ_ENTRY] = _repack_zip_bytes(jij_raw, r2)
            elif suite == "etf":
                ein = {t: zf.read(t) for t in ETF_TARGETS}
                rc1, m1, r1 = _run_java_suite(javac, java, asm_cp, work, "etf", mode, ein)
                msgs.append(m1)
                rc_max = max(rc_max, rc1)
                outer_repls.update(r1)
            elif suite == "fancymenu":
                fin = {t: zf.read(t) for t in FM_TARGETS}
                rc1, m1, r1 = _run_java_suite(javac, java, asm_cp, work, "fancymenu", mode, fin)
                msgs.append(m1)
                rc_max = max(rc_max, rc1)
                outer_repls.update(r1)

        if rc_max == 0 and mode == "--apply" and outer_repls:
            _rewrite_jar(jar_path, outer_repls)
            msgs.append(f"WRITTEN={len(outer_repls)} SHA256={sha256_file(jar_path)} SIZE={jar_path.stat().st_size}")
        elif rc_max == 0 and mode == "--apply":
            msgs.append("ALREADY_PATCHED")
        return rc_max, " | ".join(msgs)


def self_test(jar_path: Path, asm_dir: str | None = None) -> int:
    suite = detect_suite(jar_path)
    with tempfile.TemporaryDirectory(prefix="selftest_s11_") as td:
        work = Path(td)
        c1 = work / "c1.jar"
        c2 = work / "c2.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)

        rc_a1, m_a1 = process_jar(c1, "--apply", asm_dir)
        h1 = sha256_file(c1)
        rc_chk, m_chk = process_jar(c1, "--check", asm_dir)
        rc_a2, m_a2 = process_jar(c1, "--apply", asm_dir)
        h2 = sha256_file(c1)
        rc_b1, _ = process_jar(c2, "--apply", asm_dir)
        h3 = sha256_file(c2)

        dups = 0
        bad_jij: list[str] = []
        with zipfile.ZipFile(c1, "r") as zf:
            tz = zf.testzip()
            names = zf.namelist()
            dups = len(names) - len(set(names))
            for n in names:
                if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                    with zipfile.ZipFile(io.BytesIO(zf.read(n)), "r") as jz:
                        jtz = jz.testzip()
                        jdups = len(jz.namelist()) - len(set(jz.namelist()))
                        if jtz is not None or jdups:
                            bad_jij.append(n)

        # Negative test: confirm corrupted class triggers non-zero exit
        neg = work / "neg.jar"
        repls: dict[str, bytes] = {}
        with zipfile.ZipFile(jar_path, "r") as zin:
            if suite == "tr7zw":
                repls[TR7ZW_OUTER_TARGETS[0]] = b"not-a-class"
            elif suite == "etf":
                repls[ETF_TARGETS[0]] = b"not-a-class"
            elif suite == "fancymenu":
                repls[FM_TARGETS[0]] = b"not-a-class"
        shutil.copy2(jar_path, neg)
        _rewrite_jar(neg, repls)
        neg_ok = False
        try:
            rc_neg, _ = process_jar(neg, "--check", asm_dir)
            neg_ok = rc_neg != 0
        except Exception:
            neg_ok = True

        idem = (h1 == h2) and ("ALREADY_PATCHED" in m_a2)
        det = h1 == h3
        ok = (rc_a1 == 0 and rc_chk == 0 and rc_a2 == 0 and rc_b1 == 0
              and idem and det and neg_ok and tz is None and dups == 0 and not bad_jij)
        print(
            f"SELF_TEST[{suite}] r1=({rc_a1},{m_a1}) chk=({rc_chk},{m_chk}) r2=({rc_a2},{m_a2}) "
            f"IDEM={idem} DET={det} NEG={neg_ok} testzip={tz} dups={dups} bad_jij={bad_jij}"
        )
        return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("--asm-dir", default=None)
    ap.add_argument("jars", nargs="+", type=Path)
    args = ap.parse_args(argv)

    rc = 0
    for jar in args.jars:
        if not jar.is_file():
            print(f"ERROR: JAR not found: {jar}", file=sys.stderr)
            return 2
        if args.self_test:
            rc = max(rc, self_test(jar, args.asm_dir))
        else:
            mode_str = "--apply" if args.apply else "--check"
            r, msg = process_jar(jar, mode_str, args.asm_dir)
            print(f"{jar.name}: {msg}")
            rc = max(rc, r)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
