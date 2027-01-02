#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for kaira-fractal-vulkan-26.4-1.0.0.jar.

Task: fix/kairavk-null-anim-info

Root cause:
  Under Potato Mode (`-Doalgocraft.potato=true`), `PotatoSpriteOptimizer` freezes
  and strips sprite animations, leaving `SpriteContents$AnimationState.animationInfo`
  as `null`. `KairaMixinPlugin.patchSpriteAnimationState(ClassNode)` synthesizes
  `kaira$fastNeedsToDraw(Z)Z` and `kaira$initFrameCache()[I` which dereference
  `this.animationInfo.frames` and `this.animationInfo.interpolateFrames` without
  null checks, throwing `NullPointerException: Cannot read field "frames" because
  "this.animationInfo" is null` inside `TextureAtlas.kaira$uploadAnimationFramesFast`.

Fix:
  1. Compiles and transplants `private static void oalgo$guardNullAnimationInfo(ClassNode)`
     and marker `public static boolean oalgo$nullAnimInfoPatched()` into
     `com/kaira/vk/mixin/KairaMixinPlugin`.
  2. Hooks `com/kaira/vk/mixin/KairaMixinPlugin.patchSpriteAnimationState(ClassNode)`
     immediately before every `RETURN` instruction to call
     `KairaMixinPlugin.oalgo$guardNullAnimationInfo(cn)` (zero stack delta at `RETURN`,
     zero frame changes required in `KairaMixinPlugin`).
  3. Inside `oalgo$guardNullAnimationInfo(ClassNode cn)`:
     - Locates field `animationInfo` with descriptor
       `Lnet/minecraft/client/renderer/texture/SpriteContents$AnimatedTexture;`
       (falling back to the first field with that descriptor).
     - Prepends an `F_SAME`-only null guard on `this.<animField>` and
       `this.<animField>.frames` to `kaira$fastNeedsToDraw(Z)Z` (returning `false`)
       and `kaira$initFrameCache()[I` (returning `null`, which
       `SpriteAnimationStateMixin.kaira$tickCachedArrays()` already handles by caching
       `KairaBootstrap.EMPTY_INT_ARRAY`).

Safety invariants:
  - Uses `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY on patched JAR classes
    (never `COMPUTE_FRAMES` or `EXPAND_FRAMES`), explicit `FrameNode(F_SAME)` frames
    (zero `DUP`/`POP`/`F_SAME1`), and verifies with OW2 ASM `CheckClassAdapter` +
    `BasicVerifier` + classfile major <= 69.
  - Preserves `ZIP_STORED` for nested JARs (`META-INF/jarjar/*.jar`), strips
    `.SF/.RSA/.DSA/.EC` signatures, and performs atomic temp-file replacement.

Usage:
  python port/tools/patch_kairavk_null_anim_info_26_4.py --check <jar_or_mods_dir>
  python port/tools/patch_kairavk_null_anim_info_26_4.py --apply <jar_or_mods_dir>
  python port/tools/patch_kairavk_null_anim_info_26_4.py --self-test [jar_or_mods_dir]

Exit codes:
  0  patched / already patched / self-test passed
  1  unpatched (--check)
  2  error / missing target / invalid jar
"""
from __future__ import annotations

import argparse
import os
import shutil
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

JAR_NAME = "kaira-fractal-vulkan-26.4-1.0.0.jar"
MIXIN_PLUGIN_CLASS = "com/kaira/vk/mixin/KairaMixinPlugin.class"

STUB_SOURCES: dict[str, str] = {
    "com/kaira/vk/mixin/KairaMixinPlugin.java": r"""
package com.kaira.vk.mixin;

import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;

public final class KairaMixinPlugin {
    private KairaMixinPlugin() {}

    public static boolean oalgo$nullAnimInfoPatched() {
        return true;
    }

    private static void oalgo$guardNullAnimationInfo(ClassNode cn) {
        if (cn == null || cn.fields == null || cn.methods == null) {
            return;
        }
        String animDesc = "Lnet/minecraft/client/renderer/texture/SpriteContents$AnimatedTexture;";
        String animOwner = "net/minecraft/client/renderer/texture/SpriteContents$AnimatedTexture";
        String animField = null;
        String fallbackField = null;
        for (FieldNode f : cn.fields) {
            if (animDesc.equals(f.desc)) {
                if ("animationInfo".equals(f.name)) {
                    animField = f.name;
                    break;
                }
                if (fallbackField == null) {
                    fallbackField = f.name;
                }
            }
        }
        if (animField == null) {
            animField = fallbackField;
        }
        if (animField == null) {
            return;
        }

        String owner = cn.name;
        for (MethodNode m : cn.methods) {
            if (m.instructions == null || m.instructions.size() == 0) {
                continue;
            }
            if ("kaira$fastNeedsToDraw".equals(m.name) && "(Z)Z".equals(m.desc)) {
                LabelNode retFalse = new LabelNode();
                LabelNode nonNull = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                guard.add(new FieldInsnNode(Opcodes.GETFIELD, owner, animField, animDesc));
                guard.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
                guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                guard.add(new FieldInsnNode(Opcodes.GETFIELD, owner, animField, animDesc));
                guard.add(new FieldInsnNode(Opcodes.GETFIELD, animOwner, "frames", "Ljava/util/List;"));
                guard.add(new JumpInsnNode(Opcodes.IFNONNULL, nonNull));
                guard.add(retFalse);
                guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                guard.add(new InsnNode(Opcodes.ICONST_0));
                guard.add(new InsnNode(Opcodes.IRETURN));
                guard.add(nonNull);
                guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                m.instructions.insert(guard);
                m.maxStack = Math.max(m.maxStack, 4);
            } else if ("kaira$initFrameCache".equals(m.name) && "()[I".equals(m.desc)) {
                LabelNode retNull = new LabelNode();
                LabelNode nonNull = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                guard.add(new FieldInsnNode(Opcodes.GETFIELD, owner, animField, animDesc));
                guard.add(new JumpInsnNode(Opcodes.IFNULL, retNull));
                guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                guard.add(new FieldInsnNode(Opcodes.GETFIELD, owner, animField, animDesc));
                guard.add(new FieldInsnNode(Opcodes.GETFIELD, animOwner, "frames", "Ljava/util/List;"));
                guard.add(new JumpInsnNode(Opcodes.IFNONNULL, nonNull));
                guard.add(retNull);
                guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                guard.add(new InsnNode(Opcodes.ACONST_NULL));
                guard.add(new InsnNode(Opcodes.ARETURN));
                guard.add(nonNull);
                guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                m.instructions.insert(guard);
                m.maxStack = Math.max(m.maxStack, 3);
            }
        }
    }
}
""",
}

PATCHER_JAVA = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchKairaVkNullAnimInfo {
    private static final String PLUGIN_OWNER = "com/kaira/vk/mixin/KairaMixinPlugin";
    private static final String MARKER_METHOD = "oalgo$nullAnimInfoPatched";
    private static final String MARKER_DESC = "()Z";
    private static final String HELPER_METHOD = "oalgo$guardNullAnimationInfo";
    private static final String HELPER_DESC = "(Lorg/objectweb/asm/tree/ClassNode;)V";
    private static final String TARGET_METHOD = "patchSpriteAnimationState";
    private static final String TARGET_DESC = "(Lorg/objectweb/asm/tree/ClassNode;)V";
    private static final int MAX_CLASS_MAJOR = 69;

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) {
                return m;
            }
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

    private static AbstractInsnNode prevNonLine(AbstractInsnNode n) {
        AbstractInsnNode cur = n.getPrevious();
        while (cur != null && cur.getType() == AbstractInsnNode.LINE) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    private static boolean isReturnHooked(AbstractInsnNode retInsn) {
        AbstractInsnNode prev1 = prevNonLine(retInsn);
        if (!(prev1 instanceof MethodInsnNode mi)
                || mi.getOpcode() != Opcodes.INVOKESTATIC
                || !PLUGIN_OWNER.equals(mi.owner)
                || !HELPER_METHOD.equals(mi.name)
                || !HELPER_DESC.equals(mi.desc)) {
            return false;
        }
        AbstractInsnNode prev2 = prevNonLine(prev1);
        return prev2 instanceof VarInsnNode vi
                && vi.getOpcode() == Opcodes.ALOAD
                && vi.var == 0;
    }

    private static boolean hasGuardHook(MethodNode target) {
        int returns = 0;
        int hooked = 0;
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                returns++;
                if (isReturnHooked(n)) {
                    hooked++;
                }
            }
        }
        return returns > 0 && hooked == returns;
    }

    public static void verifyClass(byte[] bytecode, String label) throws Exception {
        ClassReader cr = new ClassReader(bytecode);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        int major = cn.version & 0xFFFF;
        if (major > MAX_CLASS_MAJOR) {
            throw new IllegalStateException(label + " classfile major " + major + " > " + MAX_CLASS_MAJOR);
        }

        Set<String> seenFields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            String key = f.name + ":" + f.desc;
            if (!seenFields.add(key)) {
                throw new IllegalStateException(label + " duplicate field " + key);
            }
        }
        Set<String> seenMethods = new HashSet<>();
        for (MethodNode m : cn.methods) {
            String key = m.name + m.desc;
            if (!seenMethods.add(key)) {
                throw new IllegalStateException(label + " duplicate method " + key);
            }
        }

        new ClassReader(bytecode).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);

        for (MethodNode m : cn.methods) {
            if (m.instructions.size() == 0) {
                continue;
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(cn.name, m);
        }
    }

    private static byte[] patchMixinPlugin(byte[] inBytes, byte[] stubBytes) throws Exception {
        ClassReader cr = new ClassReader(inBytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode target = requireMethod(cn, TARGET_METHOD, TARGET_DESC);
        boolean hasMarker = findMethod(cn, MARKER_METHOD, MARKER_DESC) != null;
        boolean hasHelper = findMethod(cn, HELPER_METHOD, HELPER_DESC) != null;
        boolean hooked = hasGuardHook(target);
        if (hasMarker && hasHelper && hooked) {
            return null;
        }

        ClassNode stub = new ClassNode();
        new ClassReader(stubBytes).accept(stub, 0);

        if (!hasMarker) {
            cn.methods.add(requireMethod(stub, MARKER_METHOD, MARKER_DESC));
        }
        if (!hasHelper) {
            cn.methods.add(requireMethod(stub, HELPER_METHOD, HELPER_DESC));
        }

        List<AbstractInsnNode> returns = new ArrayList<>();
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                returns.add(n);
            }
        }
        if (returns.isEmpty()) {
            throw new IllegalStateException("No RETURN instructions in " + PLUGIN_OWNER + "." + TARGET_METHOD);
        }

        for (AbstractInsnNode ret : returns) {
            if (!isReturnHooked(ret)) {
                InsnList hook = new InsnList();
                hook.add(new VarInsnNode(Opcodes.ALOAD, 0));
                hook.add(new MethodInsnNode(
                    Opcodes.INVOKESTATIC,
                    PLUGIN_OWNER,
                    HELPER_METHOD,
                    HELPER_DESC,
                    false
                ));
                target.instructions.insertBefore(ret, hook);
            }
        }

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out, PLUGIN_OWNER);
        return out;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path pluginIn = Path.of(args[1]);
        Path stubClass = Path.of(args[2]);
        Path pluginOut = Path.of(args[3]);

        byte[] pluginBytes = Files.readAllBytes(pluginIn);
        ClassNode cn = new ClassNode();
        new ClassReader(pluginBytes).accept(cn, 0);
        MethodNode target = requireMethod(cn, TARGET_METHOD, TARGET_DESC);

        boolean hasMarker = findMethod(cn, MARKER_METHOD, MARKER_DESC) != null;
        boolean hasHelper = findMethod(cn, HELPER_METHOD, HELPER_DESC) != null;
        boolean hooked = hasGuardHook(target);
        boolean patched = hasMarker && hasHelper && hooked;

        if ("check".equals(mode)) {
            if (patched) {
                verifyClass(pluginBytes, PLUGIN_OWNER);
                System.out.println("PATCHED marker=true helper=true hook=true");
                System.exit(0);
            }
            System.out.println("UNPATCHED marker=" + hasMarker + " helper=" + hasHelper + " hook=" + hooked);
            System.exit(1);
        }

        if (!"apply".equals(mode)) {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }

        if (patched) {
            System.out.println("ALREADY_PATCHED");
            return;
        }

        byte[] stubBytes = Files.readAllBytes(stubClass);
        byte[] outBytes = patchMixinPlugin(pluginBytes, stubBytes);
        Files.write(pluginOut, outBytes != null ? outBytes : pluginBytes);
        System.out.println("PATCHED plugin=" + (outBytes != null));
    }
}
"""

SELFTEST_SOURCES: dict[str, str] = {
    "org/spongepowered/asm/mixin/extensibility/IMixinInfo.java": r"""
package org.spongepowered.asm.mixin.extensibility;
public interface IMixinInfo {}
""",
    "org/spongepowered/asm/mixin/extensibility/IMixinConfigPlugin.java": r"""
package org.spongepowered.asm.mixin.extensibility;
import java.util.List;
import java.util.Set;
import org.objectweb.asm.tree.ClassNode;
public interface IMixinConfigPlugin {
    void onLoad(String mixinPackage);
    String getRefMapperConfig();
    boolean shouldApplyMixin(String targetClassName, String mixinClassName);
    void acceptTargets(Set<String> myTargets, Set<String> otherTargets);
    List<String> getMixins();
    void preApply(String targetClassName, ClassNode targetClass, String mixinClassName, IMixinInfo mixinInfo);
    void postApply(String targetClassName, ClassNode targetClass, String mixinClassName, IMixinInfo mixinInfo);
}
""",
    "net/minecraft/client/renderer/texture/SpriteContents.java": r"""
package net.minecraft.client.renderer.texture;
import java.util.List;
public class SpriteContents {
    public static class AnimatedTexture {
        public List<?> frames;
        public boolean interpolateFrames;

        public AnimatedTexture(List<?> frames, boolean interpolateFrames) {
            this.frames = frames;
            this.interpolateFrames = interpolateFrames;
        }
    }

    public static class FrameInfo {
        public int index;
        public int time;

        public FrameInfo(int index, int time) {
            this.index = index;
            this.time = time;
        }
    }
}
""",
    "com/kaira/vk/bootstrap/KairaBootstrap.java": r"""
package com.kaira.vk.bootstrap;
public final class KairaBootstrap {
    public static final int[] EMPTY_INT_ARRAY = new int[0];
    public static boolean isCachedAnimateOnlyVisible() {
        return false;
    }
}
""",
    "oalgo/selftest/SyntheticAnimStateSodium.java": r"""
package oalgo.selftest;

import com.kaira.vk.bootstrap.KairaBootstrap;
import java.util.List;
import net.minecraft.client.renderer.texture.SpriteContents;

public class SyntheticAnimStateSodium {
    public SpriteContents.AnimatedTexture animationInfo;
    public boolean isDirty;
    public int frame;
    public int subFrame;
    public boolean sodium$hasUploadedAllOnce;
    public boolean sodium$wasActiveThisTick;
    public int[] kaira$frameTimes;
    public int[] kaira$frameIndices;

    private void sodium$preTick() {}

    public boolean needsToDraw() {
        this.sodium$preTick();
        return this.isDirty;
    }

    public boolean kaira$fastNeedsToDraw(boolean animateOnlyVisible) {
        return this.needsToDraw();
    }

    public int[] kaira$initFrameCache() {
        return KairaBootstrap.EMPTY_INT_ARRAY;
    }

    private int[] kaira$buildFrameArrays(List<?> frames) {
        if (frames == null || frames.isEmpty()) {
            this.kaira$frameIndices = KairaBootstrap.EMPTY_INT_ARRAY;
            this.kaira$frameTimes = KairaBootstrap.EMPTY_INT_ARRAY;
            return KairaBootstrap.EMPTY_INT_ARRAY;
        }
        int n = frames.size();
        int[] times = new int[n];
        int[] indices = new int[n];
        for (int i = 0; i < n; i++) {
            Object f = frames.get(i);
            times[i] = kaira$readFrameTime(f);
            indices[i] = kaira$readFrameIndex(f);
        }
        this.kaira$frameIndices = indices;
        this.kaira$frameTimes = times;
        return times;
    }

    private static int kaira$readFrameTime(Object o) {
        return 1;
    }

    private static int kaira$readFrameIndex(Object o) {
        return 0;
    }
}
""",
    "oalgo/selftest/SyntheticAnimStateVanilla.java": r"""
package oalgo.selftest;

import com.kaira.vk.bootstrap.KairaBootstrap;
import java.util.List;
import net.minecraft.client.renderer.texture.SpriteContents;

public class SyntheticAnimStateVanilla {
    public SpriteContents.AnimatedTexture animationInfo;
    public boolean isDirty;
    public int frame;
    public int subFrame;
    public int[] kaira$frameTimes;
    public int[] kaira$frameIndices;

    public boolean needsToDraw() {
        return this.isDirty;
    }

    public boolean kaira$fastNeedsToDraw(boolean animateOnlyVisible) {
        return this.needsToDraw();
    }

    public int[] kaira$initFrameCache() {
        return KairaBootstrap.EMPTY_INT_ARRAY;
    }

    private int[] kaira$buildFrameArrays(List<?> frames) {
        if (frames == null || frames.isEmpty()) {
            this.kaira$frameIndices = KairaBootstrap.EMPTY_INT_ARRAY;
            this.kaira$frameTimes = KairaBootstrap.EMPTY_INT_ARRAY;
            return KairaBootstrap.EMPTY_INT_ARRAY;
        }
        int n = frames.size();
        int[] times = new int[n];
        int[] indices = new int[n];
        for (int i = 0; i < n; i++) {
            Object f = frames.get(i);
            times[i] = kaira$readFrameTime(f);
            indices[i] = kaira$readFrameIndex(f);
        }
        this.kaira$frameIndices = indices;
        this.kaira$frameTimes = times;
        return times;
    }

    private static int kaira$readFrameTime(Object o) {
        return 1;
    }

    private static int kaira$readFrameIndex(Object o) {
        return 0;
    }
}
""",
    "oalgo/selftest/SyntheticAnimStateUnrewritten.java": r"""
package oalgo.selftest;

import com.kaira.vk.bootstrap.KairaBootstrap;
import java.util.List;
import net.minecraft.client.renderer.texture.SpriteContents;

public class SyntheticAnimStateUnrewritten {
    public SpriteContents.AnimatedTexture animationInfo;
    public boolean isDirty;
    public int frame;
    public int subFrame;
    public int[] kaira$frameTimes;
    public int[] kaira$frameIndices;

    public boolean needsToDraw() {
        return System.nanoTime() >= 0L && this.isDirty;
    }

    public boolean kaira$fastNeedsToDraw(boolean animateOnlyVisible) {
        return this.needsToDraw();
    }

    public int[] kaira$initFrameCache() {
        return KairaBootstrap.EMPTY_INT_ARRAY;
    }

    private int[] kaira$buildFrameArrays(List<?> frames) {
        if (frames == null || frames.isEmpty()) {
            this.kaira$frameIndices = KairaBootstrap.EMPTY_INT_ARRAY;
            this.kaira$frameTimes = KairaBootstrap.EMPTY_INT_ARRAY;
            return KairaBootstrap.EMPTY_INT_ARRAY;
        }
        int n = frames.size();
        int[] times = new int[n];
        int[] indices = new int[n];
        for (int i = 0; i < n; i++) {
            Object f = frames.get(i);
            times[i] = kaira$readFrameTime(f);
            indices[i] = kaira$readFrameIndex(f);
        }
        this.kaira$frameIndices = indices;
        this.kaira$frameTimes = times;
        return times;
    }

    private static int kaira$readFrameTime(Object o) {
        return 1;
    }

    private static int kaira$readFrameIndex(Object o) {
        return 0;
    }
}
""",
    "oalgo/selftest/SyntheticUnpatchedPlugin.java": r"""
package oalgo.selftest;

import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;

/** Minimal synthetic stand-in mimicking KairaMixinPlugin.patchSpriteAnimationState when no JAR is passed. */
public final class SyntheticUnpatchedPlugin {
    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) {
                return m;
            }
        }
        return null;
    }

    private static void patchSpriteAnimationState(ClassNode cn) {
        String animDesc = "Lnet/minecraft/client/renderer/texture/SpriteContents$AnimatedTexture;";
        String animOwner = "net/minecraft/client/renderer/texture/SpriteContents$AnimatedTexture";
        String frameInfoOwner = "net/minecraft/client/renderer/texture/SpriteContents$FrameInfo";
        String animField = null;
        String isDirtyField = null;
        String frameField = null;
        String uploadedField = null;
        String activeField = null;
        for (FieldNode f : cn.fields) {
            if ("animationInfo".equals(f.name) && animDesc.equals(f.desc)) {
                animField = f.name;
            } else if ("isDirty".equals(f.name) && "Z".equals(f.desc)) {
                isDirtyField = f.name;
            } else if ("frame".equals(f.name) && "I".equals(f.desc)) {
                frameField = f.name;
            } else if ("Z".equals(f.desc) && (f.name.equals("hasUploadedAllOnce") || f.name.endsWith("$hasUploadedAllOnce"))) {
                uploadedField = f.name;
            } else if ("Z".equals(f.desc) && (f.name.equals("wasActiveThisTick") || f.name.endsWith("$wasActiveThisTick"))) {
                activeField = f.name;
            }
        }
        String owner = cn.name;
        MethodNode readTime = findMethod(cn, "kaira$readFrameTime", "(Ljava/lang/Object;)I");
        if (readTime != null) {
            readTime.instructions.clear();
            readTime.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            readTime.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, frameInfoOwner));
            readTime.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, frameInfoOwner, "time", "I"));
            readTime.instructions.add(new InsnNode(Opcodes.IRETURN));
            readTime.maxStack = 2;
            readTime.maxLocals = 1;
        }
        MethodNode readIdx = findMethod(cn, "kaira$readFrameIndex", "(Ljava/lang/Object;)I");
        if (readIdx != null) {
            readIdx.instructions.clear();
            readIdx.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            readIdx.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, frameInfoOwner));
            readIdx.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, frameInfoOwner, "index", "I"));
            readIdx.instructions.add(new InsnNode(Opcodes.IRETURN));
            readIdx.maxStack = 2;
            readIdx.maxLocals = 1;
        }
        MethodNode initCache = findMethod(cn, "kaira$initFrameCache", "()[I");
        if (initCache != null && animField != null) {
            initCache.instructions.clear();
            initCache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            initCache.instructions.add(new InsnNode(Opcodes.DUP));
            initCache.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, owner, animField, animDesc));
            initCache.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, animOwner, "frames", "Ljava/util/List;"));
            initCache.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, owner, "kaira$buildFrameArrays", "(Ljava/util/List;)[I", false));
            initCache.instructions.add(new InsnNode(Opcodes.ARETURN));
            initCache.maxStack = 3;
            initCache.maxLocals = 1;
        }
        MethodNode fastNeeds = findMethod(cn, "kaira$fastNeedsToDraw", "(Z)Z");
        MethodNode origNeeds = findMethod(cn, "needsToDraw", "()Z");
        if (fastNeeds != null && origNeeds != null && animField != null && isDirtyField != null && frameField != null) {
            boolean safe = true;
            boolean hasPreTick = false;
            for (var n = origNeeds.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi) {
                    if (owner.equals(mi.owner) && mi.name.contains("preTick")) {
                        hasPreTick = true;
                    } else {
                        safe = false;
                        break;
                    }
                }
            }
            if (safe && (!hasPreTick || (uploadedField != null && activeField != null))) {
                InsnList il = new InsnList();
                LabelNode checkInterp = new LabelNode();
                LabelNode retTrue = new LabelNode();
                LabelNode retFalse = new LabelNode();
                if (hasPreTick) {
                    LabelNode afterUpload = new LabelNode();
                    il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, uploadedField, "Z"));
                    il.add(new JumpInsnNode(Opcodes.IFNE, afterUpload));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, frameField, "I"));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, animField, animDesc));
                    il.add(new FieldInsnNode(Opcodes.GETFIELD, animOwner, "frames", "Ljava/util/List;"));
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                    il.add(new InsnNode(Opcodes.ICONST_1));
                    il.add(new InsnNode(Opcodes.ISUB));
                    il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, checkInterp));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    il.add(new InsnNode(Opcodes.ICONST_1));
                    il.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, uploadedField, "Z"));
                    il.add(afterUpload);
                    il.add(new VarInsnNode(Opcodes.ILOAD, 1));
                    il.add(new JumpInsnNode(Opcodes.IFEQ, checkInterp));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, activeField, "Z"));
                    il.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));
                }
                il.add(checkInterp);
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, animField, animDesc));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, animOwner, "interpolateFrames", "Z"));
                il.add(new JumpInsnNode(Opcodes.IFNE, retTrue));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, isDirtyField, "Z"));
                il.add(new JumpInsnNode(Opcodes.IFNE, retTrue));
                il.add(retFalse);
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new InsnNode(Opcodes.IRETURN));
                il.add(retTrue);
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new InsnNode(Opcodes.IRETURN));
                fastNeeds.instructions.clear();
                fastNeeds.instructions.add(il);
                fastNeeds.tryCatchBlocks.clear();
                fastNeeds.localVariables = null;
                fastNeeds.maxStack = 4;
                fastNeeds.maxLocals = 2;
            }
        }
    }
}
""",
    "oalgo/selftest/SelfTestKairaVkNullAnimInfo.java": r"""
package oalgo.selftest;

import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import net.minecraft.client.renderer.texture.SpriteContents;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class SelfTestKairaVkNullAnimInfo {
    private static final class ChildFirstLoader extends ClassLoader {
        private final Map<String, byte[]> classes = new HashMap<>();

        ChildFirstLoader(ClassLoader parent) {
            super(parent);
        }

        void put(String binaryName, byte[] bytecode) {
            classes.put(binaryName, bytecode);
        }

        @Override
        protected Class<?> loadClass(String name, boolean resolve) throws ClassNotFoundException {
            byte[] data = classes.get(name);
            if (data != null) {
                Class<?> existing = findLoadedClass(name);
                if (existing == null) {
                    existing = defineClass(name, data, 0, data.length);
                }
                if (resolve) {
                    resolveClass(existing);
                }
                return existing;
            }
            return super.loadClass(name, resolve);
        }
    }

    private static void verifyBytecode(byte[] bytecode, String label) throws Exception {
        ClassReader cr = new ClassReader(bytecode);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        int major = cn.version & 0xFFFF;
        if (major > 69) {
            throw new AssertionError(label + " major=" + major + " > 69");
        }
        new ClassReader(bytecode).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        for (MethodNode m : cn.methods) {
            if (m.instructions.size() == 0) {
                continue;
            }
            new Analyzer<>(new BasicVerifier()).analyze(cn.name, m);
        }
    }

    private static void assertGuardUsesOnlyFSame(ClassNode cn, String methodName, String methodDesc) {
        MethodNode target = null;
        for (MethodNode m : cn.methods) {
            if (methodName.equals(m.name) && methodDesc.equals(m.desc)) {
                target = m;
                break;
            }
        }
        if (target == null) {
            throw new AssertionError("Missing method " + cn.name + "." + methodName + methodDesc);
        }
        int frameCount = 0;
        int seenGuardInsns = 0;
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null && seenGuardInsns < 14; n = n.getNext()) {
            seenGuardInsns++;
            int op = n.getOpcode();
            if (op == Opcodes.DUP || op == Opcodes.POP) {
                throw new AssertionError(cn.name + "." + methodName + " guard used forbidden DUP/POP opcode=" + op);
            }
            if (n instanceof FrameNode fn) {
                if (fn.type != Opcodes.F_SAME) {
                    throw new AssertionError(cn.name + "." + methodName + " guard used non-F_SAME frame type=" + fn.type);
                }
                frameCount++;
            }
        }
        if (frameCount != 2) {
            throw new AssertionError(cn.name + "." + methodName + " expected 2 F_SAME frames in guard, got " + frameCount);
        }
    }

    private static byte[] emitTargetClass(ClassNode cn, boolean computeMaxsOnly, ClassLoader loader) throws Exception {
        // BasicVerifier on the raw post-patch ClassNode
        for (MethodNode m : cn.methods) {
            if (m.instructions.size() == 0) {
                continue;
            }
            new Analyzer<>(new BasicVerifier()).analyze(cn.name, m);
        }
        if (computeMaxsOnly) {
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] out = cw.toByteArray();
            verifyBytecode(out, cn.name + "(COMPUTE_MAXS)");
            return out;
        }
        // Emulate SpongeMixin's MixinClassWriter frame computation after postApply for KairaVK's own frameless labels
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS | ClassWriter.COMPUTE_FRAMES) {
            @Override
            protected ClassLoader getClassLoader() {
                return loader;
            }
        };
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyBytecode(out, cn.name + "(MixinWriter)");
        return out;
    }

    private static void assertEq(String msg, Object expected, Object actual) {
        if (expected == null ? actual != null : !expected.equals(actual)) {
            throw new AssertionError(msg + ": expected=" + expected + " actual=" + actual);
        }
    }

    private static void runBehaviorSuite(
            Method patchSpriteAnimState,
            Path classesRoot,
            String binaryName,
            boolean isSodium,
            boolean isRewrittenNeedsToDraw,
            boolean computeMaxsOnly) throws Exception {
        String internal = binaryName.replace('.', '/');
        byte[] origBytes = Files.readAllBytes(classesRoot.resolve(internal + ".class"));
        ClassNode cn = new ClassNode();
        new ClassReader(origBytes).accept(cn, 0);

        patchSpriteAnimState.invoke(null, cn);

        assertGuardUsesOnlyFSame(cn, "kaira$fastNeedsToDraw", "(Z)Z");
        assertGuardUsesOnlyFSame(cn, "kaira$initFrameCache", "()[I");

        ChildFirstLoader testLoader = new ChildFirstLoader(SelfTestKairaVkNullAnimInfo.class.getClassLoader());
        byte[] patchedBytes = emitTargetClass(cn, computeMaxsOnly, testLoader);
        testLoader.put(binaryName, patchedBytes);

        Class<?> cls = testLoader.loadClass(binaryName);
        Object inst = cls.getDeclaredConstructor().newInstance();

        Field fAnim = cls.getField("animationInfo");
        Field fDirty = cls.getField("isDirty");
        Field fFrame = cls.getField("frame");
        Field fFrameIndices = cls.getField("kaira$frameIndices");
        Method mFastNeeds = cls.getMethod("kaira$fastNeedsToDraw", boolean.class);
        Method mInitCache = cls.getMethod("kaira$initFrameCache");

        // (a) animationInfo == null -> false / null, zero NPE
        fAnim.set(inst, null);
        fDirty.setBoolean(inst, true);
        assertEq(binaryName + " (a) fastNeeds(false)", false, mFastNeeds.invoke(inst, false));
        assertEq(binaryName + " (a) fastNeeds(true)", false, mFastNeeds.invoke(inst, true));
        assertEq(binaryName + " (a) initFrameCache()", null, mInitCache.invoke(inst));

        // (b) animationInfo != null, animationInfo.frames == null -> false / null, zero NPE
        fAnim.set(inst, new SpriteContents.AnimatedTexture(null, true));
        fDirty.setBoolean(inst, true);
        assertEq(binaryName + " (b) fastNeeds(false)", false, mFastNeeds.invoke(inst, false));
        assertEq(binaryName + " (b) fastNeeds(true)", false, mFastNeeds.invoke(inst, true));
        assertEq(binaryName + " (b) initFrameCache()", null, mInitCache.invoke(inst));

        // (c) valid animationInfo -> normal behavior
        List<SpriteContents.FrameInfo> frames = List.of(
            new SpriteContents.FrameInfo(0, 2),
            new SpriteContents.FrameInfo(1, 5)
        );
        SpriteContents.AnimatedTexture validAnim = new SpriteContents.AnimatedTexture(frames, false);
        fAnim.set(inst, validAnim);
        fDirty.setBoolean(inst, false);
        assertEq(binaryName + " (c) clean/no-interp fastNeeds(false)", false, mFastNeeds.invoke(inst, false));

        fDirty.setBoolean(inst, true);
        assertEq(binaryName + " (c) dirty fastNeeds(false)", true, mFastNeeds.invoke(inst, false));

        if (isRewrittenNeedsToDraw) {
            fDirty.setBoolean(inst, false);
            validAnim.interpolateFrames = true;
            assertEq(binaryName + " (c) interp fastNeeds(false)", true, mFastNeeds.invoke(inst, false));
            validAnim.interpolateFrames = false;
        }

        if (isSodium) {
            Field fUploaded = cls.getField("sodium$hasUploadedAllOnce");
            Field fActive = cls.getField("sodium$wasActiveThisTick");
            fUploaded.setBoolean(inst, true);
            fActive.setBoolean(inst, false);
            fDirty.setBoolean(inst, true);
            assertEq(binaryName + " (c) sodium inactive fastNeeds(true)", false, mFastNeeds.invoke(inst, true));

            fActive.setBoolean(inst, true);
            assertEq(binaryName + " (c) sodium active fastNeeds(true)", true, mFastNeeds.invoke(inst, true));

            fUploaded.setBoolean(inst, false);
            fFrame.setInt(inst, 1);
            fDirty.setBoolean(inst, true);
            assertEq(binaryName + " (c) sodium last-frame fastNeeds(false)", true, mFastNeeds.invoke(inst, false));
            assertEq(binaryName + " (c) sodium marked hasUploadedAllOnce", true, fUploaded.getBoolean(inst));
        }

        int[] times = (int[]) mInitCache.invoke(inst);
        if (times == null || !Arrays.equals(times, new int[]{2, 5})) {
            throw new AssertionError(binaryName + " (c) initFrameCache unexpected times=" + Arrays.toString(times));
        }
        int[] indices = (int[]) fFrameIndices.get(inst);
        if (indices == null || !Arrays.equals(indices, new int[]{0, 1})) {
            throw new AssertionError(binaryName + " (c) initFrameCache unexpected indices=" + Arrays.toString(indices));
        }
    }

    public static void main(String[] args) throws Exception {
        Path pluginClassPath = Path.of(args[0]);
        Path classesRoot = Path.of(args[1]);

        byte[] pluginBytes = Files.readAllBytes(pluginClassPath);
        verifyBytecode(pluginBytes, "com/kaira/vk/mixin/KairaMixinPlugin");

        ChildFirstLoader pluginLoader = new ChildFirstLoader(SelfTestKairaVkNullAnimInfo.class.getClassLoader());
        pluginLoader.put("com.kaira.vk.mixin.KairaMixinPlugin", pluginBytes);

        Class<?> pluginCls = pluginLoader.loadClass("com.kaira.vk.mixin.KairaMixinPlugin");
        Method marker = pluginCls.getMethod("oalgo$nullAnimInfoPatched");
        assertEq("marker oalgo$nullAnimInfoPatched()", true, marker.invoke(null));

        Method patchSpriteAnimState = pluginCls.getDeclaredMethod("patchSpriteAnimationState", ClassNode.class);
        patchSpriteAnimState.setAccessible(true);

        // 1. Sodium preTick path (exact Potato + KairaVK crash path)
        runBehaviorSuite(
            patchSpriteAnimState,
            classesRoot,
            "oalgo.selftest.SyntheticAnimStateSodium",
            true,
            true,
            false
        );
        // 2. Vanilla (non-Sodium) path
        runBehaviorSuite(
            patchSpriteAnimState,
            classesRoot,
            "oalgo.selftest.SyntheticAnimStateVanilla",
            false,
            true,
            false
        );
        // 3. Pure COMPUTE_MAXS frame verification (no COMPUTE_FRAMES) on both guarded methods
        runBehaviorSuite(
            patchSpriteAnimState,
            classesRoot,
            "oalgo.selftest.SyntheticAnimStateUnrewritten",
            false,
            false,
            true
        );

        System.out.println("RUNTIME_SELFTEST_PASS scenarios=3(sodium,vanilla,compute_maxs_frames) cases=a,b,c");
    }
}
""",
}


def compile_tools(tmp: Path) -> tuple[str, str, Path]:
    asm_cp = find_asm_classpath()
    javac, java_exe = find_java_tools()

    stub_src_dir = tmp / "stub_src"
    stub_out_dir = tmp / "stub_out"
    stub_out_dir.mkdir(parents=True, exist_ok=True)
    stub_files: list[str] = []
    for rel, content in STUB_SOURCES.items():
        path = stub_src_dir / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content.lstrip(), encoding="utf-8")
        stub_files.append(str(path))
    subprocess.run([javac, "-cp", asm_cp, "-d", str(stub_out_dir), *stub_files], check=True)

    patch_src = tmp / "PatchKairaVkNullAnimInfo.java"
    patch_out = tmp / "patch_out"
    patch_out.mkdir(parents=True, exist_ok=True)
    patch_src.write_text(PATCHER_JAVA.lstrip(), encoding="utf-8")
    subprocess.run([javac, "-cp", asm_cp, "-d", str(patch_out), str(patch_src)], check=True)

    cp = str(patch_out) + os.pathsep + asm_cp
    stub_class = stub_out_dir / MIXIN_PLUGIN_CLASS
    return cp, java_exe, stub_class


def compile_selftest_classes(tmp: Path, asm_cp: str) -> Path:
    javac, _ = find_java_tools()
    st_src_dir = tmp / "selftest_src"
    st_out_dir = tmp / "selftest_out"
    st_out_dir.mkdir(parents=True, exist_ok=True)
    files: list[str] = []
    for rel, content in SELFTEST_SOURCES.items():
        path = st_src_dir / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content.lstrip(), encoding="utf-8")
        files.append(str(path))
    subprocess.run([javac, "-cp", asm_cp, "-d", str(st_out_dir), *files], check=True)
    return st_out_dir


def resolve_jar(target: str) -> Path:
    p = Path(target)
    return p / JAR_NAME if p.is_dir() else p


def rewrite_jar_clean(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".oalgo_tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                if info.filename in seen:
                    raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                seen.add(info.filename)
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                fn_low = info.filename.lower()
                if fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar"):
                    stored_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    stored_info.compress_type = zipfile.ZIP_STORED
                    stored_info.external_attr = info.external_attr
                    stored_info.create_system = info.create_system
                    stored_info.comment = info.comment
                    write_zip_entry(zout, stored_info, data)
                else:
                    write_zip_entry(zout, info, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def verify_nested_jars(jar_path: Path) -> list[str]:
    bad: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        for info in zf.infolist():
            fn_low = info.filename.lower()
            if fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    bad.append(info.filename)
    return bad


def run_check(jar_path: Path, cp: str, java_exe: str, stub_class: Path, tmp: Path) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if MIXIN_PLUGIN_CLASS not in zf.namelist():
            print(f"ERROR: Missing {MIXIN_PLUGIN_CLASS} in {jar_path}", file=sys.stderr)
            return 2
        plugin_in = tmp / "plugin_check_in.class"
        plugin_out = tmp / "plugin_check_out.class"
        plugin_in.write_bytes(zf.read(MIXIN_PLUGIN_CLASS))
    proc = subprocess.run(
        [
            java_exe,
            "-cp",
            cp,
            "PatchKairaVkNullAnimInfo",
            "check",
            str(plugin_in),
            str(stub_class),
            str(plugin_out),
        ],
        capture_output=True,
        text=True,
    )
    msg = (proc.stdout + proc.stderr).strip()
    if proc.returncode == 0:
        print(f"OK {jar_path.name}: {msg}")
        return 0
    if proc.returncode == 1:
        print(f"UNPATCHED {jar_path.name}: {msg}")
        return 1
    print(f"ERROR {jar_path.name}: {msg}", file=sys.stderr)
    return 2


def run_apply(jar_path: Path, cp: str, java_exe: str, stub_class: Path, tmp: Path) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if MIXIN_PLUGIN_CLASS not in zf.namelist():
            print(f"ERROR: Missing {MIXIN_PLUGIN_CLASS} in {jar_path}", file=sys.stderr)
            return 2
        plugin_bytes = zf.read(MIXIN_PLUGIN_CLASS)
    plugin_in = tmp / "plugin_apply_in.class"
    plugin_out = tmp / "plugin_apply_out.class"
    plugin_in.write_bytes(plugin_bytes)
    proc = subprocess.run(
        [
            java_exe,
            "-cp",
            cp,
            "PatchKairaVkNullAnimInfo",
            "apply",
            str(plugin_in),
            str(stub_class),
            str(plugin_out),
        ],
        capture_output=True,
        text=True,
    )
    msg = (proc.stdout + proc.stderr).strip()
    if proc.returncode != 0:
        print(f"ERROR {jar_path.name}: {msg}", file=sys.stderr)
        return 2
    if "ALREADY_PATCHED" in proc.stdout:
        print(f"ALREADY_PATCHED {jar_path.name}")
        return 0
    new_plugin = plugin_out.read_bytes()
    if new_plugin == plugin_bytes:
        print(f"ALREADY_PATCHED {jar_path.name}")
        return 0
    rewrite_jar_clean(jar_path, {MIXIN_PLUGIN_CLASS: new_plugin})
    bad_nested = verify_nested_jars(jar_path)
    if bad_nested:
        print(f"ERROR: nested JARs not ZIP_STORED in {jar_path.name}: {bad_nested}", file=sys.stderr)
        return 2
    print(f"PATCHED {jar_path.name}: {msg}")
    return 0


def build_synthetic_plugin_jar(tmp: Path, st_out_dir: Path, asm_cp: str, java_exe: str) -> Path:
    """Remap SyntheticUnpatchedPlugin -> com/kaira/vk/mixin/KairaMixinPlugin inside a temp JAR."""
    remap_src = tmp / "RemapSyntheticPlugin.java"
    remap_out = tmp / "remap_out"
    remap_out.mkdir(parents=True, exist_ok=True)
    remap_src.write_text(
        r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.commons.ClassRemapper;
import org.objectweb.asm.commons.Remapper;

public class RemapSyntheticPlugin {
    public static void main(String[] args) throws Exception {
        byte[] in = Files.readAllBytes(Path.of(args[0]));
        ClassReader cr = new ClassReader(in);
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        Remapper remapper = new Remapper() {
            @Override
            public String map(String internalName) {
                return "oalgo/selftest/SyntheticUnpatchedPlugin".equals(internalName)
                    ? "com/kaira/vk/mixin/KairaMixinPlugin"
                    : internalName;
            }
        };
        cr.accept(new ClassRemapper(cw, remapper), 0);
        Files.write(Path.of(args[1]), cw.toByteArray());
    }
}
""".lstrip(),
        encoding="utf-8",
    )
    javac, _ = find_java_tools()
    subprocess.run([javac, "-cp", asm_cp, "-d", str(remap_out), str(remap_src)], check=True)
    src_cls = st_out_dir / "oalgo/selftest/SyntheticUnpatchedPlugin.class"
    remapped_cls = tmp / "SyntheticKairaMixinPlugin.class"
    subprocess.run(
        [
            java_exe,
            "-cp",
            str(remap_out) + os.pathsep + asm_cp,
            "RemapSyntheticPlugin",
            str(src_cls),
            str(remapped_cls),
        ],
        check=True,
    )
    syn_jar = tmp / "synthetic-kaira.jar"
    with zipfile.ZipFile(syn_jar, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(MIXIN_PLUGIN_CLASS, remapped_cls.read_bytes())
    return syn_jar


def run_runtime_selftest(jar_path: Path, st_out_dir: Path, asm_cp: str, java_exe: str, tmp: Path) -> bool:
    patched_cls = tmp / "patched_plugin_for_runtime.class"
    with zipfile.ZipFile(jar_path, "r") as zf:
        patched_cls.write_bytes(zf.read(MIXIN_PLUGIN_CLASS))
    st_cp = str(st_out_dir) + os.pathsep + asm_cp
    proc = subprocess.run(
        [
            java_exe,
            "-Xverify:all",
            "-cp",
            st_cp,
            "oalgo.selftest.SelfTestKairaVkNullAnimInfo",
            str(patched_cls),
            str(st_out_dir),
        ],
        capture_output=True,
        text=True,
    )
    msg = (proc.stdout + proc.stderr).strip()
    if proc.returncode != 0:
        print(f"SELF-TEST RUNTIME FAIL: {msg}", file=sys.stderr)
        return False
    print(msg)
    return True


def run_self_test(jar_path: Path | None, cp: str, java_exe: str, stub_class: Path, tmp: Path) -> int:
    asm_cp = find_asm_classpath()
    st_out_dir = compile_selftest_classes(tmp, asm_cp)

    # Always exercise NEG -> apply -> check -> idempotent apply on a synthetic unpatched JAR
    syn_jar = build_synthetic_plugin_jar(tmp, st_out_dir, asm_cp, java_exe)
    if run_check(syn_jar, cp, java_exe, stub_class, tmp) != 1:
        print("SELF-TEST FAIL: synthetic unpatched jar did not exit 1 on --check", file=sys.stderr)
        return 2
    if run_apply(syn_jar, cp, java_exe, stub_class, tmp) != 0:
        print("SELF-TEST FAIL: synthetic apply failed", file=sys.stderr)
        return 2
    syn_sha1 = sha256_file(syn_jar)
    if run_check(syn_jar, cp, java_exe, stub_class, tmp) != 0:
        print("SELF-TEST FAIL: synthetic check after apply failed", file=sys.stderr)
        return 2
    if run_apply(syn_jar, cp, java_exe, stub_class, tmp) != 0:
        print("SELF-TEST FAIL: synthetic second apply failed", file=sys.stderr)
        return 2
    if sha256_file(syn_jar) != syn_sha1:
        print("SELF-TEST FAIL: synthetic apply not idempotent", file=sys.stderr)
        return 2
    if not run_runtime_selftest(syn_jar, st_out_dir, asm_cp, java_exe, tmp):
        return 2

    if jar_path is None:
        print(f"SELF-TEST PASS: SYNTHETIC_NEG=True IDEM=True RUNTIME=True sha256={syn_sha1}")
        return 0

    work = tmp / "selftest.jar"
    shutil.copy2(jar_path, work)
    c0 = run_check(work, cp, java_exe, stub_class, tmp)
    if c0 not in (0, 1):
        print(f"SELF-TEST FAIL: initial check returned {c0}", file=sys.stderr)
        return 2
    was_unpatched = c0 == 1
    if run_apply(work, cp, java_exe, stub_class, tmp) != 0:
        print("SELF-TEST FAIL: first apply failed", file=sys.stderr)
        return 2
    sha1 = sha256_file(work)
    if run_check(work, cp, java_exe, stub_class, tmp) != 0:
        print("SELF-TEST FAIL: check after apply failed", file=sys.stderr)
        return 2
    if run_apply(work, cp, java_exe, stub_class, tmp) != 0:
        print("SELF-TEST FAIL: second apply failed", file=sys.stderr)
        return 2
    sha2 = sha256_file(work)
    if sha1 != sha2:
        print(f"SELF-TEST FAIL: non-idempotent apply {sha1} != {sha2}", file=sys.stderr)
        return 2
    bad_nested = verify_nested_jars(work)
    if bad_nested:
        print(f"SELF-TEST FAIL: deflated nested jars {bad_nested}", file=sys.stderr)
        return 2
    if not run_runtime_selftest(work, st_out_dir, asm_cp, java_exe, tmp):
        return 2
    print(
        f"SELF-TEST PASS: JAR_NEG={was_unpatched} SYNTHETIC_NEG=True "
        f"IDEM=True NESTED_STORED=True RUNTIME=True sha256={sha1}"
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="exit 0 if patched, 1 if unpatched")
    mode.add_argument("--apply", action="store_true", help="apply patch in place")
    mode.add_argument(
        "--self-test",
        action="store_true",
        help="run ASM + runtime self-test on synthetic and optional target JAR copy",
    )
    parser.add_argument("target", nargs="?", help="KairaVK JAR path or mods directory")
    args = parser.parse_args()

    jar_path: Path | None = None
    if args.target is not None:
        jar_path = resolve_jar(args.target)
        if not jar_path.is_file():
            print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
            return 2
    elif not args.self_test:
        print("ERROR: target JAR or mods directory is required for --check/--apply", file=sys.stderr)
        return 2

    try:
        with tempfile.TemporaryDirectory(prefix="oalgo_kairavk_null_anim_info_") as td:
            tmp = Path(td)
            cp, java_exe, stub_class = compile_tools(tmp)
            if args.check:
                assert jar_path is not None
                return run_check(jar_path, cp, java_exe, stub_class, tmp)
            if args.apply:
                assert jar_path is not None
                return run_apply(jar_path, cp, java_exe, stub_class, tmp)
            return run_self_test(jar_path, cp, java_exe, stub_class, tmp)
    except (OSError, zipfile.BadZipFile, subprocess.CalledProcessError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
