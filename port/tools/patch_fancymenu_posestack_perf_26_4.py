#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for FancyMenu-Suite-26.4.jar (MC 26.4).

Eliminates two Spark P0 hotspots in FancyMenu-Suite-26.4.jar:

1. `de/keksuccino/fancymenu/mixin/mixins/common/client/MixinPoseStack`
   (6.24% Shaders ON Render thread self-time in `ThreadLocalMap.getEntryAfterMiss`
   + `ArrayDeque`/`TranslationState`/`RotationState`/`Quaternionf` alloc storm):
   - Every reference to `RenderTranslationUtil`, `RenderScaleUtil`, and
     `RenderRotationUtil` across FancyMenu-Suite and all client mods is 100%
     GUI/HUD-only, yet `MixinPoseStack` ran on EVERY 3D world and Iris shadow-pass
     `PoseStack` (including Create `SuperByteBuffer`, FunctionalStorage drawers,
     entities, block entities), allocating 3 `ArrayDeque`s per `new PoseStack()`,
     allocating `TranslationState`/`RotationState` on every `pushPose()`,
     allocating `Quaternionf` on `rotate(Axis, float)`/`rotateDegrees(Axis, float)`,
     and executing 3x `ThreadLocal.get()`/`set()` per `pushPose`/`popPose`.
   - Fix:
     a) Remove `ACC_FINAL` from the 3 `@Unique` `Deque` fields
        (`renderScaleStack_FancyMenu`, `renderTranslationStack_FancyMenu`,
        `renderRotationStack_FancyMenu`) and strip eager `new ArrayDeque()`
        allocations from `<init>()V` so every 3D `new PoseStack()` allocates
        zero `ArrayDeque`s.
     b) Fast-path early-return (`if (RenderSystem.isRenderingLevel) return;`) at
        the entry of all 7 `@Inject` hooks (`after_pushPose_FancyMenu`,
        `after_popPose_FancyMenu`, `after_scale_FancyMenu`,
        `after_rotate_FancyMenu`, `after_rotateAxis_FancyMenu`,
        `after_rotateDegrees_FancyMenu`, `after_translate_FancyMenu`).
        In MC 26.4, `LevelRenderer.render(...)` sets `RenderSystem.isRenderingLevel = true`
        at entry (covering `submitFeatures`, Iris `ShadowRenderer.renderShadowPass`,
        and the main 3D pass) and clears it to `false` at exit (so all GUI/HUD
        and screen rendering has `isRenderingLevel == false`).
     c) Lazy-initialize each `ArrayDeque(4)` inside the 3
        `ensureRender*StackInitialized_FancyMenu()` helpers only when a GUI/HUD
        `PoseStack` actually uses it, and guard `after_popPose_FancyMenu` cleanly
        when any stack is `null` or empty (zero allocs, zero NPE).

2. `de/keksuccino/fancymenu/customization/screen/identifier/ScreenIdentifierHandler`
   (0.68% Shaders OFF self-time in `Class.forName0` from `isValidIdentifier(String)`):
   - `isValidIdentifier(String)` checked dynamic registries (`CustomGuiHandler.guiExists`,
     `UniversalScreenIdentifierRegistry.universalIdentifierExists`,
     `ScreenCustomization.isScreenBlacklisted`) and then invoked uncached
     `Class.forName(screenIdentifier, false, ScreenIdentifierHandler.class.getClassLoader())`
     on every GUI frame/check, causing repeated native `Class.forName0` lookups and
     `ClassNotFoundException` stack-trace allocations for non-existent class names.
   - Fix:
     Keep all 3 dynamic checks unchanged before the cache, guard `null` inputs,
     and cache the `Class.forName(id, false, cl)` existence result (`Boolean.TRUE` /
     `Boolean.FALSE`) in a bounded (<= 4096 entries) lock-free
     `ConcurrentHashMap<String, Boolean>` (`oalgo$classExistsCache`) initialized
     at the start of `<clinit>()V`.

Uses OW2 ASM 9.x with `ClassReader.accept(cn, 0)` + `ClassWriter(cr, COMPUTE_MAXS)`
ONLY (never `COMPUTE_FRAMES` or `EXPAND_FRAMES`), explicit compressed `FrameNode`s,
`CheckClassAdapter` + `BasicVerifier` + duplicate `(name, desc)` verification,
deterministic ZIP timestamps `(1980, 1, 1, 0, 0, 0)`, `ZIP_STORED` on
`META-INF/jarjar/*.jar`, and strips `.SF/.RSA/.DSA/.EC`.

Usage:
  python -B port/tools/patch_fancymenu_posestack_perf_26_4.py --check <jar_or_dir>
  python -B port/tools/patch_fancymenu_posestack_perf_26_4.py --apply <jar_or_dir>
  python -B port/tools/patch_fancymenu_posestack_perf_26_4.py --self-test <jar_or_dir>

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
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_paths,
    find_java_tool,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

JAR_NAME = "FancyMenu-Suite-26.4.jar"
POSE_MIXIN_CLASS = "de/keksuccino/fancymenu/mixin/mixins/common/client/MixinPoseStack.class"
SCREEN_ID_CLASS = "de/keksuccino/fancymenu/customization/screen/identifier/ScreenIdentifierHandler.class"
FIXED_ZIP_TIME = (1980, 1, 1, 0, 0, 0)

JAVA_PATCHER = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.AnnotationNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchFancyMenuPoseStackPerf {
    private static final String MIXIN_POSE =
            "de/keksuccino/fancymenu/mixin/mixins/common/client/MixinPoseStack";
    private static final String RENDER_SYSTEM = "com/mojang/blaze3d/systems/RenderSystem";
    private static final String DEQUE = "java/util/Deque";
    private static final String DEQUE_DESC = "Ljava/util/Deque;";
    private static final String ARRAY_DEQUE = "java/util/ArrayDeque";
    private static final String TRANS_STATE =
            "de/keksuccino/fancymenu/util/rendering/RenderTranslationUtil$TranslationState";
    private static final String ROT_STATE =
            "de/keksuccino/fancymenu/util/rendering/RenderRotationUtil$RotationState";
    private static final String UNIQUE_ANN = "Lorg/spongepowered/asm/mixin/Unique;";

    private static final String FIELD_SCALE = "renderScaleStack_FancyMenu";
    private static final String FIELD_TRANS = "renderTranslationStack_FancyMenu";
    private static final String FIELD_ROT = "renderRotationStack_FancyMenu";
    private static final String POSE_MARKER = "oalgo$poseStackPerfPatched";

    private static final String[] GUARDED_INJECT_METHODS = new String[] {
            "after_pushPose_FancyMenu:(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V",
            "after_scale_FancyMenu:(FFFLorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V",
            "after_rotate_FancyMenu:(Lorg/joml/Quaternionfc;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V",
            "after_rotateAxis_FancyMenu:(Lcom/mojang/math/Axis;FLorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V",
            "after_rotateDegrees_FancyMenu:(Lcom/mojang/math/Axis;FLorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V",
            "after_translate_FancyMenu:(FFFLorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V",
    };

    private static final String POP_METHOD = "after_popPose_FancyMenu";
    private static final String POP_DESC = "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V";

    private static final String SCREEN_ID =
            "de/keksuccino/fancymenu/customization/screen/identifier/ScreenIdentifierHandler";
    private static final String CUSTOM_GUI =
            "de/keksuccino/fancymenu/customization/customgui/CustomGuiHandler";
    private static final String UNIV_REG =
            "de/keksuccino/fancymenu/customization/screen/identifier/UniversalScreenIdentifierRegistry";
    private static final String SCREEN_CUST =
            "de/keksuccino/fancymenu/customization/ScreenCustomization";
    private static final String CHM = "java/util/concurrent/ConcurrentHashMap";
    private static final String CHM_DESC = "Ljava/util/concurrent/ConcurrentHashMap;";
    private static final String CACHE_FIELD = "oalgo$classExistsCache";
    private static final String SCREEN_ID_MARKER = "oalgo$screenIdCachePatched";
    private static final int CACHE_MAX_SIZE = 4096;

    private static FieldNode findField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name) && desc.equals(fn.desc)) {
                return fn;
            }
        }
        return null;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        MethodNode mn = findMethod(cn, name, desc);
        if (mn == null) {
            throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
        }
        return mn;
    }

    private static FieldNode requireField(ClassNode cn, String name, String desc) {
        FieldNode fn = findField(cn, name, desc);
        if (fn == null) {
            throw new IllegalStateException("Missing field " + cn.name + "." + name + ":" + desc);
        }
        return fn;
    }

    private static AbstractInsnNode firstRealInsn(InsnList il) {
        for (AbstractInsnNode n = il.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() >= 0) {
                return n;
            }
        }
        return null;
    }

    private static boolean startsWithRenderLevelGuard(MethodNode mn) {
        AbstractInsnNode first = firstRealInsn(mn.instructions);
        if (!(first instanceof FieldInsnNode fi)) {
            return false;
        }
        return fi.getOpcode() == Opcodes.GETSTATIC
                && RENDER_SYSTEM.equals(fi.owner)
                && "isRenderingLevel".equals(fi.name)
                && "Z".equals(fi.desc);
    }

    private static boolean containsNewType(MethodNode mn, String internalName) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti
                    && ti.getOpcode() == Opcodes.NEW
                    && internalName.equals(ti.desc)) {
                return true;
            }
        }
        return false;
    }

    private static boolean containsOpcode(MethodNode mn, int opcode) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == opcode) {
                return true;
            }
        }
        return false;
    }

    private static boolean containsFieldOp(MethodNode mn, int opcode, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == opcode
                    && owner.equals(fi.owner)
                    && name.equals(fi.name)
                    && desc.equals(fi.desc)) {
                return true;
            }
        }
        return false;
    }

    private static boolean isPoseMixinPatched(ClassNode cn) {
        if (findField(cn, POSE_MARKER, "Z") == null) {
            return false;
        }
        for (String fname : new String[] { FIELD_SCALE, FIELD_TRANS, FIELD_ROT }) {
            FieldNode fn = findField(cn, fname, DEQUE_DESC);
            if (fn == null || (fn.access & Opcodes.ACC_FINAL) != 0) {
                return false;
            }
        }
        MethodNode init = findMethod(cn, "<init>", "()V");
        if (init == null || containsNewType(init, ARRAY_DEQUE)) {
            return false;
        }
        MethodNode pop = findMethod(cn, POP_METHOD, POP_DESC);
        if (pop == null || !startsWithRenderLevelGuard(pop) || !containsOpcode(pop, Opcodes.IFNULL)) {
            return false;
        }
        for (String spec : GUARDED_INJECT_METHODS) {
            int sep = spec.indexOf(':');
            MethodNode mn = findMethod(cn, spec.substring(0, sep), spec.substring(sep + 1));
            if (mn == null || !startsWithRenderLevelGuard(mn)) {
                return false;
            }
        }
        for (String ens : new String[] {
                "ensureRenderScaleStackInitialized_FancyMenu",
                "ensureRenderTranslationStackInitialized_FancyMenu",
                "ensureRenderRotationStackInitialized_FancyMenu"
        }) {
            MethodNode mn = findMethod(cn, ens, "()V");
            if (mn == null || !containsNewType(mn, ARRAY_DEQUE)) {
                return false;
            }
        }
        return true;
    }

    private static void prependRenderLevelGuard(MethodNode mn) {
        if (startsWithRenderLevelGuard(mn)) {
            return;
        }
        LabelNode cont = new LabelNode();
        InsnList head = new InsnList();
        head.add(new FieldInsnNode(Opcodes.GETSTATIC, RENDER_SYSTEM, "isRenderingLevel", "Z"));
        head.add(new JumpInsnNode(Opcodes.IFEQ, cont));
        head.add(new InsnNode(Opcodes.RETURN));
        head.add(cont);
        // Entry frame == method parameters, empty stack; compressed F_SAME matches identically.
        head.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.insert(head);
    }

    private static void rewriteInit(MethodNode mn) {
        InsnList il = new InsnList();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        il.add(new InsnNode(Opcodes.RETURN));
        mn.instructions = il;
        mn.tryCatchBlocks = new ArrayList<>();
        mn.localVariables = null;
    }

    private static void emitGuardedPopBlock(
            InsnList il,
            String fieldName,
            String updateMethodName,
            LabelNode nextLabel) {
        LabelNode updateLabel = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MIXIN_POSE, fieldName, DEQUE_DESC));
        il.add(new JumpInsnNode(Opcodes.IFNULL, nextLabel));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MIXIN_POSE, fieldName, DEQUE_DESC));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DEQUE, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, nextLabel));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MIXIN_POSE, fieldName, DEQUE_DESC));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DEQUE, "size", "()I", true));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, updateLabel));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MIXIN_POSE, fieldName, DEQUE_DESC));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DEQUE, "removeLast", "()Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(updateLabel);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MIXIN_POSE, updateMethodName, "()V", false));
    }

    private static void rewriteAfterPopPose(MethodNode mn) {
        InsnList il = new InsnList();
        LabelNode lScale = new LabelNode();
        LabelNode lTrans = new LabelNode();
        LabelNode lRot = new LabelNode();
        LabelNode lDone = new LabelNode();

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, RENDER_SYSTEM, "isRenderingLevel", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lScale));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lScale);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        emitGuardedPopBlock(il, FIELD_SCALE, "updateActiveRenderScale_FancyMenu", lTrans);

        il.add(lTrans);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        emitGuardedPopBlock(il, FIELD_TRANS, "updateActiveRenderTranslation_FancyMenu", lRot);

        il.add(lRot);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        emitGuardedPopBlock(il, FIELD_ROT, "updateActiveRenderRotation_FancyMenu", lDone);

        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new InsnNode(Opcodes.RETURN));

        mn.instructions = il;
        mn.tryCatchBlocks = new ArrayList<>();
        mn.localVariables = null;
    }

    private static void emitDefaultValue(InsnList il, String kind) {
        if ("scale".equals(kind)) {
            il.add(new InsnNode(Opcodes.FCONST_1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Float", "valueOf", "(F)Ljava/lang/Float;", false));
        } else if ("translation".equals(kind)) {
            il.add(new TypeInsnNode(Opcodes.NEW, TRANS_STATE));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, TRANS_STATE, "<init>", "()V", false));
        } else if ("rotation".equals(kind)) {
            il.add(new TypeInsnNode(Opcodes.NEW, ROT_STATE));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ROT_STATE, "<init>", "()V", false));
        } else {
            throw new IllegalArgumentException("Unknown kind: " + kind);
        }
    }

    private static void rewriteEnsureStackInitialized(MethodNode mn, String fieldName, String kind) {
        InsnList il = new InsnList();
        LabelNode lNonNull = new LabelNode();
        LabelNode lRet = new LabelNode();

        // Fast-path when already initialized; lazy-alloc ArrayDeque(4) + initial element on first GUI use.
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MIXIN_POSE, fieldName, DEQUE_DESC));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));

        il.add(new TypeInsnNode(Opcodes.NEW, ARRAY_DEQUE));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_DEQUE, "<init>", "(I)V", false));
        il.add(new InsnNode(Opcodes.DUP));
        emitDefaultValue(il, kind);
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_DEQUE, "addLast", "(Ljava/lang/Object;)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.SWAP));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, MIXIN_POSE, fieldName, DEQUE_DESC));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lNonNull);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MIXIN_POSE, fieldName, DEQUE_DESC));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DEQUE, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MIXIN_POSE, fieldName, DEQUE_DESC));
        emitDefaultValue(il, kind);
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DEQUE, "addLast", "(Ljava/lang/Object;)V", true));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new InsnNode(Opcodes.RETURN));

        mn.instructions = il;
        mn.tryCatchBlocks = new ArrayList<>();
        mn.localVariables = null;
    }

    private static byte[] patchPoseMixin(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        // HARD INVARIANT: cr.accept(cn, 0) + ClassWriter(cr, COMPUTE_MAXS) ONLY
        cr.accept(cn, 0);
        if (!MIXIN_POSE.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        if (isPoseMixinPatched(cn)) {
            return raw;
        }

        // 1. Clear ACC_FINAL on the 3 Deque fields so lazy PUTFIELD outside <init> is legal in Java 25.
        requireField(cn, FIELD_SCALE, DEQUE_DESC).access &= ~Opcodes.ACC_FINAL;
        requireField(cn, FIELD_TRANS, DEQUE_DESC).access &= ~Opcodes.ACC_FINAL;
        requireField(cn, FIELD_ROT, DEQUE_DESC).access &= ~Opcodes.ACC_FINAL;

        // 2. Strip eager ArrayDeque allocations from <init>()V.
        rewriteInit(requireMethod(cn, "<init>", "()V"));

        // 3. Guard all 6 other @Inject hooks with fast-path `if (RenderSystem.isRenderingLevel) return;`.
        for (String spec : GUARDED_INJECT_METHODS) {
            int sep = spec.indexOf(':');
            MethodNode mn = requireMethod(cn, spec.substring(0, sep), spec.substring(sep + 1));
            prependRenderLevelGuard(mn);
        }

        // 4. Rewrite after_popPose_FancyMenu with isRenderingLevel fast-path + null/empty Deque guards.
        rewriteAfterPopPose(requireMethod(cn, POP_METHOD, POP_DESC));

        // 5. Rewrite the 3 ensureRender*StackInitialized_FancyMenu helpers to lazy-init ArrayDeque(4).
        rewriteEnsureStackInitialized(
                requireMethod(cn, "ensureRenderScaleStackInitialized_FancyMenu", "()V"),
                FIELD_SCALE, "scale");
        rewriteEnsureStackInitialized(
                requireMethod(cn, "ensureRenderTranslationStackInitialized_FancyMenu", "()V"),
                FIELD_TRANS, "translation");
        rewriteEnsureStackInitialized(
                requireMethod(cn, "ensureRenderRotationStackInitialized_FancyMenu", "()V"),
                FIELD_ROT, "rotation");

        // 6. Add @Unique synthetic marker field.
        if (findField(cn, POSE_MARKER, "Z") == null) {
            FieldNode marker = new FieldNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                    POSE_MARKER, "Z", null, 1);
            marker.visibleAnnotations = new ArrayList<>();
            marker.visibleAnnotations.add(new AnnotationNode(UNIQUE_ANN));
            cn.fields.add(marker);
        }

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyOutput(out);
        return out;
    }

    private static boolean isScreenIdPatched(ClassNode cn) {
        if (findField(cn, SCREEN_ID_MARKER, "Z") == null) {
            return false;
        }
        if (findField(cn, CACHE_FIELD, CHM_DESC) == null) {
            return false;
        }
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null || !containsFieldOp(clinit, Opcodes.PUTSTATIC, SCREEN_ID, CACHE_FIELD, CHM_DESC)) {
            return false;
        }
        MethodNode isValid = findMethod(cn, "isValidIdentifier", "(Ljava/lang/String;)Z");
        if (isValid == null || !containsFieldOp(isValid, Opcodes.GETSTATIC, SCREEN_ID, CACHE_FIELD, CHM_DESC)) {
            return false;
        }
        return true;
    }

    private static void rewriteIsValidIdentifier(MethodNode mn) {
        InsnList il = new InsnList();
        LabelNode lUniv = new LabelNode();
        LabelNode lBl = new LabelNode();
        LabelNode lNullChk = new LabelNode();
        LabelNode lCache = new LabelNode();
        LabelNode lMiss = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lStore = new LabelNode();
        LabelNode lRet = new LabelNode();

        // 1. Dynamic checks preserved identically before cache lookup.
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CUSTOM_GUI, "guiExists", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lUniv));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lUniv);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, UNIV_REG, "universalIdentifierExists", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lBl));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lBl);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, SCREEN_CUST, "isScreenBlacklisted", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNullChk));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        // 2. Guard null before ConcurrentHashMap lookup (original Class.forName(null, ...) caught NPE -> false).
        il.add(lNullChk);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lCache));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        // 3. Lock-free cache hit check.
        il.add(lCache);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SCREEN_ID, CACHE_FIELD, CHM_DESC));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        il.add(new InsnNode(Opcodes.IRETURN));

        // 4. Cache miss: run Class.forName(id, false, ScreenIdentifierHandler.class.getClassLoader()).
        il.add(lMiss);
        il.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[] { "java/lang/Boolean" }));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lTryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new LdcInsnNode(Type.getObjectType(SCREEN_ID)));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getClassLoader", "()Ljava/lang/ClassLoader;", false));
        il.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC,
                "java/lang/Class",
                "forName",
                "(Ljava/lang/String;ZLjava/lang/ClassLoader;)Ljava/lang/Class;",
                false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lTryEnd);
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lStore));

        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[] { "java/lang/Exception" }));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 1));

        // 5. Store bounded cache entry (both hits and misses).
        il.add(lStore);
        il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[] { Opcodes.INTEGER }, 0, null));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SCREEN_ID, CACHE_FIELD, CHM_DESC));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "size", "()I", false));
        il.add(new IntInsnNode(Opcodes.SIPUSH, CACHE_MAX_SIZE));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRet));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SCREEN_ID, CACHE_FIELD, CHM_DESC));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                CHM,
                "putIfAbsent",
                "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;",
                false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions = il;
        List<TryCatchBlockNode> tcbs = new ArrayList<>();
        tcbs.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Exception"));
        mn.tryCatchBlocks = tcbs;
        mn.localVariables = null;
    }

    private static byte[] patchScreenIdHandler(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        // HARD INVARIANT: cr.accept(cn, 0) + ClassWriter(cr, COMPUTE_MAXS) ONLY
        cr.accept(cn, 0);
        if (!SCREEN_ID.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        if (isScreenIdPatched(cn)) {
            return raw;
        }

        // 1. Add ConcurrentHashMap<String, Boolean> cache field + marker field.
        if (findField(cn, CACHE_FIELD, CHM_DESC) == null) {
            cn.fields.add(new FieldNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                    CACHE_FIELD,
                    CHM_DESC,
                    "Ljava/util/concurrent/ConcurrentHashMap<Ljava/lang/String;Ljava/lang/Boolean;>;",
                    null));
        }
        if (findField(cn, SCREEN_ID_MARKER, "Z") == null) {
            cn.fields.add(new FieldNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                    SCREEN_ID_MARKER, "Z", null, 1));
        }

        // 2. Initialize oalgo$classExistsCache at the very start of <clinit>()V.
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        if (!containsFieldOp(clinit, Opcodes.PUTSTATIC, SCREEN_ID, CACHE_FIELD, CHM_DESC)) {
            InsnList initMap = new InsnList();
            initMap.add(new TypeInsnNode(Opcodes.NEW, CHM));
            initMap.add(new InsnNode(Opcodes.DUP));
            initMap.add(new IntInsnNode(Opcodes.BIPUSH, 64));
            initMap.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CHM, "<init>", "(I)V", false));
            initMap.add(new FieldInsnNode(Opcodes.PUTSTATIC, SCREEN_ID, CACHE_FIELD, CHM_DESC));
            clinit.instructions.insert(initMap);
        }

        // 3. Rewrite isValidIdentifier(String) to cache Class.forName hits & misses.
        rewriteIsValidIdentifier(requireMethod(cn, "isValidIdentifier", "(Ljava/lang/String;)Z"));

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyOutput(out);
        return out;
    }

    private static void verifyOutput(byte[] classBytes) {
        int major = ((classBytes[6] & 0xFF) << 8) | (classBytes[7] & 0xFF);
        if (major > 69) {
            throw new IllegalStateException("Class major version > 69 (JAVA_25): " + major);
        }
        ClassReader cr = new ClassReader(classBytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        // Binary duplicate (name, desc) check on fields and methods.
        Set<String> fields = new HashSet<>();
        for (FieldNode fn : cn.fields) {
            String key = fn.name + ":" + fn.desc;
            if (!fields.add(key)) {
                throw new IllegalStateException("Duplicate field in " + cn.name + ": " + key);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode mn : cn.methods) {
            String key = mn.name + mn.desc;
            if (!methods.add(key)) {
                throw new IllegalStateException("Duplicate method in " + cn.name + ": " + key);
            }
        }

        // ASM CheckClassAdapter structural verification (off-classpath safe).
        new ClassReader(classBytes).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);

        // BasicVerifier dataflow check on every method.
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (Exception e) {
                throw new IllegalStateException(
                        "BasicVerifier failed on " + cn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 5) {
            System.err.println("Usage: PatchFancyMenuPoseStackPerf <check|apply> <poseIn> <poseOut> <sidIn> <sidOut>");
            System.exit(2);
        }
        String mode = args[0];
        Path poseIn = Paths.get(args[1]);
        Path poseOut = Paths.get(args[2]);
        Path sidIn = Paths.get(args[3]);
        Path sidOut = Paths.get(args[4]);

        byte[] poseRaw = Files.readAllBytes(poseIn);
        byte[] sidRaw = Files.readAllBytes(sidIn);

        ClassNode poseCn = new ClassNode();
        new ClassReader(poseRaw).accept(poseCn, 0);
        ClassNode sidCn = new ClassNode();
        new ClassReader(sidRaw).accept(sidCn, 0);

        if (!MIXIN_POSE.equals(poseCn.name)) {
            throw new IllegalStateException("Unexpected pose mixin class: " + poseCn.name);
        }
        if (!SCREEN_ID.equals(sidCn.name)) {
            throw new IllegalStateException("Unexpected screen id class: " + sidCn.name);
        }

        boolean posePatched = isPoseMixinPatched(poseCn);
        boolean sidPatched = isScreenIdPatched(sidCn);

        if ("check".equals(mode)) {
            if (posePatched && sidPatched) {
                System.out.println("CHECK_STATUS=PATCHED pose=true screenId=true");
                System.exit(0);
            }
            System.out.println("CHECK_STATUS=UNPATCHED pose=" + posePatched + " screenId=" + sidPatched);
            System.exit(1);
        }

        if (!"apply".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }

        if (posePatched && sidPatched) {
            Files.write(poseOut, poseRaw);
            Files.write(sidOut, sidRaw);
            System.out.println("APPLY_STATUS=ALREADY_PATCHED");
            return;
        }

        byte[] newPose = posePatched ? poseRaw : patchPoseMixin(poseRaw);
        byte[] newSid = sidPatched ? sidRaw : patchScreenIdHandler(sidRaw);
        Files.write(poseOut, newPose);
        Files.write(sidOut, newSid);
        System.out.println(
                "APPLY_STATUS=PATCHED posePatched=" + (!posePatched) + " screenIdPatched=" + (!sidPatched));
    }
}
"""


def resolve_jar(target: Path) -> Path:
    if target.is_dir():
        cand = target / JAR_NAME
        if cand.is_file():
            return cand
        raise FileNotFoundError(f"{JAR_NAME} not found in directory {target}")
    if not target.is_file():
        raise FileNotFoundError(f"JAR not found: {target}")
    return target


def _compile_patcher(work: Path) -> str:
    asm_jars = find_asm_paths()
    cp = os.pathsep.join(str(p) for p in asm_jars)
    src = work / "PatchFancyMenuPoseStackPerf.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    javac = find_java_tool("javac")
    proc = subprocess.run(
        [javac, "--release", "21", "-cp", cp, "-d", str(work), str(src)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return f"{work}{os.pathsep}{cp}"


def _read_target_classes(jar: Path) -> tuple[bytes, bytes]:
    with zipfile.ZipFile(jar, "r") as zf:
        names = set(zf.namelist())
        for req in (POSE_MIXIN_CLASS, SCREEN_ID_CLASS):
            if req not in names:
                raise KeyError(f"{jar.name} missing required entry {req}")
        return zf.read(POSE_MIXIN_CLASS), zf.read(SCREEN_ID_CLASS)


def _rewrite_jar_deterministic(jar: Path, replacements: dict[str, bytes], work: Path) -> None:
    tmp_jar = work / (jar.name + ".oalgo_tmp")
    seen: set[str] = set()
    with zipfile.ZipFile(jar, "r") as zin, zipfile.ZipFile(
        tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
    ) as zout:
        for info in zin.infolist():
            name = info.filename
            if is_signature_entry(name) or name in seen:
                continue
            seen.add(name)
            low = name.lower()
            is_jij = low.startswith("meta-inf/jarjar/") and low.endswith(".jar")
            if name in replacements:
                data = replacements[name]
                zi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                zi.compress_type = zipfile.ZIP_STORED if is_jij else zipfile.ZIP_DEFLATED
                zout.writestr(zi, data, compress_type=zi.compress_type)
            else:
                data = zin.read(name)
                zi = zipfile.ZipInfo(name, date_time=info.date_time)
                zi.external_attr = info.external_attr
                zi.internal_attr = info.internal_attr
                zi.create_system = info.create_system
                zi.comment = info.comment
                zi.extra = b""
                if info.is_dir() or is_jij or info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                    zi.file_size = len(data)
                    zi.compress_size = len(data)
                    zi.CRC = zlib.crc32(data) & 0xFFFFFFFF
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_STORED)
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED)

    verify_zip_integrity(tmp_jar)
    atomic_replace(tmp_jar, jar)


def _check_jar(target: Path) -> int:
    try:
        jar = resolve_jar(target)
        pose_raw, sid_raw = _read_target_classes(jar)
    except (OSError, KeyError, zipfile.BadZipFile) as exc:
        print(f"[ERROR] {target}: {exc}", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="fm_pose_chk_") as td:
        work = Path(td)
        pose_in = work / "pose_in.class"
        pose_out = work / "pose_out.class"
        sid_in = work / "sid_in.class"
        sid_out = work / "sid_out.class"
        pose_in.write_bytes(pose_raw)
        sid_in.write_bytes(sid_raw)
        try:
            cp = _compile_patcher(work)
        except Exception as exc:
            print(f"[ERROR] {exc}", file=sys.stderr)
            return 2
        java = find_java_tool("java")
        proc = subprocess.run(
            [
                java,
                "-XX:AOTMode=off",
                "-cp",
                cp,
                "PatchFancyMenuPoseStackPerf",
                "check",
                str(pose_in),
                str(pose_out),
                str(sid_in),
                str(sid_out),
            ],
            capture_output=True,
            text=True,
        )
        if proc.stdout:
            print(proc.stdout.strip())
        if proc.stderr:
            print(proc.stderr.strip(), file=sys.stderr)
        return proc.returncode


def _apply_jar(target: Path) -> int:
    try:
        jar = resolve_jar(target)
    except FileNotFoundError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    chk = _check_jar(jar)
    if chk == 0:
        print(f"[OK] Already patched: {jar}")
        return 0
    if chk == 2:
        return 2

    with tempfile.TemporaryDirectory(prefix="fm_pose_app_") as td:
        work = Path(td)
        pose_in = work / "pose_in.class"
        pose_out = work / "pose_out.class"
        sid_in = work / "sid_in.class"
        sid_out = work / "sid_out.class"
        try:
            pose_raw, sid_raw = _read_target_classes(jar)
            pose_in.write_bytes(pose_raw)
            sid_in.write_bytes(sid_raw)
            cp = _compile_patcher(work)
            java = find_java_tool("java")
            proc = subprocess.run(
                [
                    java,
                    "-XX:AOTMode=off",
                    "-cp",
                    cp,
                    "PatchFancyMenuPoseStackPerf",
                    "apply",
                    str(pose_in),
                    str(pose_out),
                    str(sid_in),
                    str(sid_out),
                ],
                capture_output=True,
                text=True,
            )
            if proc.stdout:
                print(proc.stdout.strip())
            if proc.returncode != 0:
                print(proc.stderr.strip(), file=sys.stderr)
                return 2

            replacements = {
                POSE_MIXIN_CLASS: pose_out.read_bytes(),
                SCREEN_ID_CLASS: sid_out.read_bytes(),
            }
            _rewrite_jar_deterministic(jar, replacements, work)
            print(f"[PATCHED] {jar} sha256={sha256_file(jar)}")
            return 0
        except Exception as exc:
            print(f"[ERROR] {exc}", file=sys.stderr)
            return 2


def _self_test(target: Path) -> int:
    try:
        jar = resolve_jar(target)
    except FileNotFoundError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="fm_pose_st_") as td:
        work = Path(td)
        bad = work / "not_a_jar.jar"
        bad.write_bytes(b"invalid")
        neg_rc = _check_jar(bad)
        if neg_rc != 2:
            print(f"[FAIL] NEG_RC={neg_rc} (expected 2)", file=sys.stderr)
            return 2

        copy1 = work / "copy1.jar"
        copy2 = work / "copy2.jar"
        shutil.copy2(jar, copy1)
        shutil.copy2(jar, copy2)

        pre_rc = _check_jar(copy1)
        if pre_rc not in (0, 1):
            print(f"[FAIL] pre_rc={pre_rc}", file=sys.stderr)
            return 2

        if _apply_jar(copy1) != 0:
            return 2
        post_rc = _check_jar(copy1)
        sha1 = sha256_file(copy1)

        if _apply_jar(copy1) != 0:
            return 2
        sha1_idem = sha256_file(copy1)

        if _apply_jar(copy2) != 0:
            return 2
        sha2 = sha256_file(copy2)

        with zipfile.ZipFile(copy1, "r") as zf:
            bad_zip = zf.testzip()
            names = zf.namelist()
            dups = len(names) - len(set(names))
            sigs = [n for n in names if is_signature_entry(n)]
            bad_jij = [
                info.filename
                for info in zf.infolist()
                if info.filename.lower().startswith("meta-inf/jarjar/")
                and info.filename.lower().endswith(".jar")
                and info.compress_type != zipfile.ZIP_STORED
            ]
            major_pose = int.from_bytes(zf.read(POSE_MIXIN_CLASS)[6:8], "big")
            major_sid = int.from_bytes(zf.read(SCREEN_ID_CLASS)[6:8], "big")
            max_major = max(major_pose, major_sid)

        idem = sha1 == sha1_idem
        det = sha1 == sha2
        print(
            f"SELFTEST pre={pre_rc} post={post_rc} IDEM={idem} DET={det} "
            f"NEG_RC={neg_rc} bad_zip={bad_zip} dups={dups} sigs={len(sigs)} "
            f"bad_jij={len(bad_jij)} max_major={max_major} sha={sha1[:16]}"
        )
        if (
            post_rc != 0
            or not idem
            or not det
            or bad_zip is not None
            or dups != 0
            or sigs
            or bad_jij
            or max_major > 69
        ):
            return 2
        return 0


def main() -> int:
    ap = argparse.ArgumentParser(
        description=(
            "Eliminate MixinPoseStack 3D-world ThreadLocal/ArrayDeque overhead and cache "
            "ScreenIdentifierHandler.isValidIdentifier Class.forName in FancyMenu-Suite-26.4.jar (MC 26.4)"
        )
    )
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", type=Path, help="Check if jar is patched (0=yes, 1=no, 2=err)")
    grp.add_argument("--apply", type=Path, help="Apply patch atomically to jar")
    grp.add_argument("--self-test", type=Path, help="Run idempotency/determinism/negative self-test on temp copies")
    args = ap.parse_args()
    if args.check:
        return _check_jar(args.check)
    if args.apply:
        return _apply_jar(args.apply)
    return _self_test(args.self_test)


if __name__ == "__main__":
    raise SystemExit(main())
