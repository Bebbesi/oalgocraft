#!/usr/bin/env python3
"""Wave 4 Slice 27 OW2 ASM 9.x patcher (MC 26.4 / NeoForge 26.4.0.32-beta).

Deterministic, idempotent --apply / --check / --self-test patcher covering 3 canonical JARs:
  1. iris-neoforge-1.12.5+mc26.4.1.jar (1 fix)
     - net/irisshaders/iris/mixin/MixinLevelRenderer.iris$beginWeather:
       Update @At(INVOKE) target for CustomWeatherEffectRenderer.renderSnowAndRain
       to include the MC/NeoForge 26.4 OitStage parameter so Iris weather hooks fire
       for modded custom weather renderers.
  2. DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar (1 fix)
     - mobius/seedrenderer/gpu/ComputeProgram.dispatch(III)V:
       OR GL_BUFFER_UPDATE_BARRIER_BIT (0x0200) into glMemoryBarrier
       (0x2000 -> 0x2200) so subsequent glGetBufferSubData readbacks in GpuSelfTest
       and AsyncCullBatch satisfy OpenGL 4.3+ memory barrier ordering.
  3. DistantHorizons-3.4.1-26.4-fabric-neoforge.jar (5 classes, 6 thread-safety fixes)
     - FullDataToRenderDataTransformer:
       * snowLayerBlockStates: mark volatile and populate into a ThreadLocal HashSet
         before publishing (keeps field descriptor Ljava/util/HashSet; and keeps the
         minecraft:snow lookup array intact for prior patcher compatibility).
       * BROKEN_POS_SET (LongOpenHashSet): synchronize contains/add via static helpers.
     - BiomeWrapper.BROKEN_RESOURCE_LOCATION_STRINGS (HashSet): synchronize contains/add.
     - BlockStateWrapper.BROKEN_RESOURCE_LOCATIONS (HashSet): synchronize contains/add.
     - ClientBlockStateColorCache.{BROKEN_BLOCK_STATES,BLOCK_STATES_THAT_NEED_LEVEL}:
       synchronize contains/add outside RESOLVE_LOCK.
     - PhantomArrayListPool.POOL_LIST (ArrayList): synchronize add/size/get against
       concurrent pool registration and RECYCLER_THREAD iteration.

Uses OW2 ASM 9.x ClassWriter.COMPUTE_MAXS with explicit F_NEW frames only.
Preserves every ZipEntry compress_type (including nested JiJ JARs as ZIP_STORED).
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_classpath, find_jdk_bin, sha256_file, verify_zip_integrity

DEFAULT_JARS = {
    "iris": Path(r"C:\oalgocraft\_build\iris-staged\iris-neoforge-1.12.5+mc26.4.1.jar"),
    "dh": Path(r"C:\oalgocraft\_build\missing-mods-staged\DistantHorizons-3.4.1-26.4-fabric-neoforge.jar"),
    "seedgen": Path(r"C:\oalgocraft\_build\missing-mods-staged\DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar"),
}

JAVA_PATCHER_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public final class PatchW4Slice27 {
    private static final String OLD_WEATHER_TARGET =
        "Lnet/neoforged/neoforge/client/CustomWeatherEffectRenderer;renderSnowAndRain("
        + "Lnet/minecraft/client/renderer/state/level/LevelRenderState;"
        + "Lnet/minecraft/client/renderer/state/level/WeatherRenderState;"
        + "Lnet/minecraft/world/phys/Vec3;"
        + "Lcom/mojang/renderpearl/api/commands/RenderPass;)Z";
    private static final String NEW_WEATHER_TARGET =
        "Lnet/neoforged/neoforge/client/CustomWeatherEffectRenderer;renderSnowAndRain("
        + "Lnet/minecraft/client/renderer/state/level/LevelRenderState;"
        + "Lnet/minecraft/client/renderer/state/level/WeatherRenderState;"
        + "Lnet/minecraft/world/phys/Vec3;"
        + "Lnet/minecraft/client/renderer/oit/OitStage;"
        + "Lcom/mojang/renderpearl/api/commands/RenderPass;)Z";

    private static final String HASH_SET = "java/util/HashSet";
    private static final String ARRAY_LIST = "java/util/ArrayList";
    private static final String LONG_SET = "it/unimi/dsi/fastutil/longs/LongOpenHashSet";
    private static final String THREAD_LOCAL = "java/lang/ThreadLocal";

    private static ClassNode readClass(byte[] raw, int flags) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, flags);
        return cn;
    }

    private static byte[] writeClass(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && (desc == null || m.desc.equals(desc))) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + (desc == null ? "" : desc));
    }

    private static FieldNode requireField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name) && (desc == null || f.desc.equals(desc))) return f;
        }
        throw new IllegalStateException("Missing field " + cn.name + "." + name + (desc == null ? "" : desc));
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return true;
        }
        return false;
    }

    private static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name) && f.desc.equals(desc)) return true;
        }
        return false;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null) {
            n = n.getNext();
            if (n != null && n.getOpcode() >= 0) return n;
        }
        return null;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null) {
            n = n.getPrevious();
            if (n != null && n.getOpcode() >= 0) return n;
        }
        return null;
    }

    private static void addHashSetHelpers(ClassNode cn) {
        String cDesc = "(Ljava/util/HashSet;Ljava/lang/Object;)Z";
        if (!hasMethod(cn, "oalgo$syncContains", cDesc)) {
            MethodNode m = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED,
                "oalgo$syncContains", cDesc, null, null);
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HASH_SET, "contains", "(Ljava/lang/Object;)Z", false));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }
        if (!hasMethod(cn, "oalgo$syncAdd", cDesc)) {
            MethodNode m = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED,
                "oalgo$syncAdd", cDesc, null, null);
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HASH_SET, "add", "(Ljava/lang/Object;)Z", false));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }
    }

    private static int rewriteStaticHashSetCalls(ClassNode cn, Set<String> fieldNames) {
        int replaced = 0;
        int already = 0;
        for (MethodNode mn : cn.methods) {
            if (mn.name.startsWith("oalgo$")) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (!(n instanceof FieldInsnNode fi) || fi.getOpcode() != Opcodes.GETSTATIC) continue;
                if (!fi.owner.equals(cn.name) || !fieldNames.contains(fi.name) || !"Ljava/util/HashSet;".equals(fi.desc)) continue;
                // Find the matching INVOKEVIRTUAL HashSet.(contains|add) or already-patched INVOKESTATIC
                AbstractInsnNode cur = nextReal(fi);
                for (int steps = 0; cur != null && steps < 8; steps++, cur = nextReal(cur)) {
                    if (cur instanceof MethodInsnNode mi) {
                        if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL && HASH_SET.equals(mi.owner)
                                && "(Ljava/lang/Object;)Z".equals(mi.desc)
                                && ("contains".equals(mi.name) || "add".equals(mi.name))) {
                            mi.setOpcode(Opcodes.INVOKESTATIC);
                            mi.owner = cn.name;
                            mi.name = "contains".equals(mi.name) ? "oalgo$syncContains" : "oalgo$syncAdd";
                            mi.desc = "(Ljava/util/HashSet;Ljava/lang/Object;)Z";
                            mi.itf = false;
                            replaced++;
                            break;
                        }
                        if (mi.getOpcode() == Opcodes.INVOKESTATIC && cn.name.equals(mi.owner)
                                && ("oalgo$syncContains".equals(mi.name) || "oalgo$syncAdd".equals(mi.name))) {
                            already++;
                            break;
                        }
                    }
                }
            }
        }
        if (replaced == 0 && already == 0) {
            throw new IllegalStateException("Found 0 HashSet call sites for " + fieldNames + " in " + cn.name);
        }
        if (replaced > 0) addHashSetHelpers(cn);
        return replaced;
    }

    private static byte[] patchIrisWeather(byte[] raw, List<String> changed, List<String> already) {
        ClassNode cn = readClass(raw, 0);
        MethodNode m = requireMethod(cn, "iris$beginWeather",
            "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        boolean foundOld = false;
        boolean foundNew = false;
        if (m.visibleAnnotations != null) {
            for (AnnotationNode an : m.visibleAnnotations) {
                if (!"Lorg/spongepowered/asm/mixin/injection/Inject;".equals(an.desc) || an.values == null) continue;
                for (int i = 0; i < an.values.size(); i += 2) {
                    if (!"at".equals(an.values.get(i))) continue;
                    Object atVal = an.values.get(i + 1);
                    List<AnnotationNode> ats = new ArrayList<>();
                    if (atVal instanceof AnnotationNode single) ats.add(single);
                    else if (atVal instanceof List<?> list) {
                        for (Object o : list) if (o instanceof AnnotationNode x) ats.add(x);
                    }
                    for (AnnotationNode at : ats) {
                        if (at.values == null) continue;
                        for (int j = 0; j < at.values.size(); j += 2) {
                            if (!"target".equals(at.values.get(j))) continue;
                            String t = (String) at.values.get(j + 1);
                            if (OLD_WEATHER_TARGET.equals(t)) {
                                at.values.set(j + 1, NEW_WEATHER_TARGET);
                                foundOld = true;
                            } else if (NEW_WEATHER_TARGET.equals(t)) {
                                foundNew = true;
                            }
                        }
                    }
                }
            }
        }
        if (foundOld) {
            changed.add("iris:MixinLevelRenderer.iris$beginWeather");
            return writeClass(cn);
        }
        if (foundNew) {
            already.add("iris:MixinLevelRenderer.iris$beginWeather");
            return null;
        }
        throw new IllegalStateException("MixinLevelRenderer.iris$beginWeather CustomWeatherEffectRenderer target not found");
    }

    private static byte[] patchSeedGenBarrier(byte[] raw, List<String> changed, List<String> already) {
        ClassNode cn = readClass(raw, 0);
        MethodNode m = requireMethod(cn, "dispatch", "(III)V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && "org/lwjgl/opengl/GL43".equals(mi.owner)
                    && "glMemoryBarrier".equals(mi.name)
                    && "(I)V".equals(mi.desc)) {
                AbstractInsnNode prev = prevReal(mi);
                if (prev instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.SIPUSH) {
                    if (ii.operand == 0x2000) {
                        ii.operand = 0x2200;
                        changed.add("seedgen:ComputeProgram.dispatch");
                        return writeClass(cn);
                    }
                    if (ii.operand == 0x2200) {
                        already.add("seedgen:ComputeProgram.dispatch");
                        return null;
                    }
                    throw new IllegalStateException("Unexpected glMemoryBarrier operand in ComputeProgram.dispatch: " + ii.operand);
                }
                throw new IllegalStateException("Expected SIPUSH before glMemoryBarrier in ComputeProgram.dispatch");
            }
        }
        throw new IllegalStateException("glMemoryBarrier not found in ComputeProgram.dispatch");
    }

    private static byte[] patchDhFullDataToRender(byte[] raw, List<String> changed, List<String> already) {
        ClassNode cn = readClass(raw, ClassReader.EXPAND_FRAMES);
        FieldNode snowField = requireField(cn, "snowLayerBlockStates", "Ljava/util/HashSet;");
        requireField(cn, "BROKEN_POS_SET", "Lit/unimi/dsi/fastutil/longs/LongOpenHashSet;");

        boolean snowDone = hasMethod(cn, "oalgo$publishSnowBuild", "()V");
        boolean brokenDone = hasMethod(cn, "oalgo$syncLongContains", "(Lit/unimi/dsi/fastutil/longs/LongOpenHashSet;J)Z");
        boolean modified = false;

        // 1. Thread-safe BROKEN_POS_SET
        if (!brokenDone) {
            int replaced = 0;
            for (MethodNode mn : cn.methods) {
                if (mn.name.startsWith("oalgo$")) continue;
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (!(n instanceof FieldInsnNode fi) || fi.getOpcode() != Opcodes.GETSTATIC) continue;
                    if (!cn.name.equals(fi.owner) || !"BROKEN_POS_SET".equals(fi.name)) continue;
                    AbstractInsnNode cur = nextReal(fi);
                    for (int steps = 0; cur != null && steps < 8; steps++, cur = nextReal(cur)) {
                        if (cur instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                                && LONG_SET.equals(mi.owner) && "(J)Z".equals(mi.desc)
                                && ("contains".equals(mi.name) || "add".equals(mi.name))) {
                            mi.setOpcode(Opcodes.INVOKESTATIC);
                            mi.owner = cn.name;
                            mi.name = "contains".equals(mi.name) ? "oalgo$syncLongContains" : "oalgo$syncLongAdd";
                            mi.desc = "(Lit/unimi/dsi/fastutil/longs/LongOpenHashSet;J)Z";
                            mi.itf = false;
                            replaced++;
                            break;
                        }
                    }
                }
            }
            if (replaced < 2) {
                throw new IllegalStateException("Expected >=2 BROKEN_POS_SET calls, found " + replaced);
            }
            MethodNode mContains = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED,
                "oalgo$syncLongContains", "(Lit/unimi/dsi/fastutil/longs/LongOpenHashSet;J)Z", null, null);
            mContains.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mContains.instructions.add(new VarInsnNode(Opcodes.LLOAD, 1));
            mContains.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LONG_SET, "contains", "(J)Z", false));
            mContains.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(mContains);

            MethodNode mAdd = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED,
                "oalgo$syncLongAdd", "(Lit/unimi/dsi/fastutil/longs/LongOpenHashSet;J)Z", null, null);
            mAdd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mAdd.instructions.add(new VarInsnNode(Opcodes.LLOAD, 1));
            mAdd.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LONG_SET, "add", "(J)Z", false));
            mAdd.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(mAdd);
            modified = true;
        }

        // 2. Thread-safe lazy initialization & publication of snowLayerBlockStates
        if (!snowDone) {
            snowField.access |= Opcodes.ACC_VOLATILE;
            if (!hasField(cn, "oalgo$snowBuild", "Ljava/lang/ThreadLocal;")) {
                cn.fields.add(new FieldNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                    "oalgo$snowBuild", "Ljava/lang/ThreadLocal;", null, null));
            }
            MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
            AbstractInsnNode ret = null;
            for (AbstractInsnNode n = clinit.instructions.getLast(); n != null; n = n.getPrevious()) {
                if (n.getOpcode() == Opcodes.RETURN) { ret = n; break; }
            }
            if (ret == null) throw new IllegalStateException("No RETURN in FullDataToRenderDataTransformer.<clinit>");
            InsnList initTl = new InsnList();
            initTl.add(new TypeInsnNode(Opcodes.NEW, THREAD_LOCAL));
            initTl.add(new InsnNode(Opcodes.DUP));
            initTl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, THREAD_LOCAL, "<init>", "()V", false));
            initTl.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$snowBuild", "Ljava/lang/ThreadLocal;"));
            clinit.instructions.insertBefore(ret, initTl);

            MethodNode target = requireMethod(cn, "setRenderColumnView", null);
            FieldInsnNode firstGet = null;
            FieldInsnNode firstPut = null;
            FieldInsnNode loopGet = null;
            FieldInsnNode useGet = null;
            for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && cn.name.equals(fi.owner)
                        && "snowLayerBlockStates".equals(fi.name) && "Ljava/util/HashSet;".equals(fi.desc)) {
                    if (fi.getOpcode() == Opcodes.GETSTATIC) {
                        if (firstGet == null) firstGet = fi;
                        else if (loopGet == null) loopGet = fi;
                        else if (useGet == null) useGet = fi;
                    } else if (fi.getOpcode() == Opcodes.PUTSTATIC && firstPut == null) {
                        firstPut = fi;
                    }
                }
            }
            if (firstGet == null || firstPut == null || loopGet == null || useGet == null) {
                throw new IllegalStateException("Unexpected snowLayerBlockStates layout in " + cn.name + ".setRenderColumnView");
            }
            AbstractInsnNode ifNonNull = nextReal(firstGet);
            if (!(ifNonNull instanceof JumpInsnNode jnn) || jnn.getOpcode() != Opcodes.IFNONNULL) {
                throw new IllegalStateException("Expected IFNONNULL after first snowLayerBlockStates load");
            }
            LabelNode afterInitLabel = jnn.label;

            // Find the IF_ICMPGE that exits the outer snow-block loop directly to afterInitLabel
            JumpInsnNode outerExit = null;
            for (AbstractInsnNode n = firstPut; n != null && n != afterInitLabel; n = n.getNext()) {
                if (n instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IF_ICMPGE && j.label == afterInitLabel) {
                    outerExit = j;
                    break;
                }
            }
            if (outerExit == null) {
                throw new IllegalStateException("Could not locate outer snow loop exit IF_ICMPGE");
            }

            // Capture expanded F_NEW frame at afterInitLabel so L_pub has the exact verifier state
            FrameNode afterFrame = null;
            for (AbstractInsnNode n = afterInitLabel.getNext(); n != null && n.getOpcode() < 0; n = n.getNext()) {
                if (n instanceof FrameNode fn) { afterFrame = fn; break; }
            }
            if (afterFrame == null || afterFrame.type != Opcodes.F_NEW) {
                throw new IllegalStateException("Expected expanded F_NEW frame at snowLayerBlockStates afterInitLabel");
            }

            // Replace PUTSTATIC with oalgo$beginSnowBuild(HashSet)V
            target.instructions.set(firstPut, new MethodInsnNode(
                Opcodes.INVOKESTATIC, cn.name, "oalgo$beginSnowBuild", "(Ljava/util/HashSet;)V", false));
            // Replace loop GETSTATIC with oalgo$currentSnowBuild()HashSet
            target.instructions.set(loopGet, new MethodInsnNode(
                Opcodes.INVOKESTATIC, cn.name, "oalgo$currentSnowBuild", "()Ljava/util/HashSet;", false));
            // Replace lookup GETSTATIC with oalgo$getSnowSet()HashSet
            target.instructions.set(useGet, new MethodInsnNode(
                Opcodes.INVOKESTATIC, cn.name, "oalgo$getSnowSet", "()Ljava/util/HashSet;", false));

            // Insert publish block immediately before afterInitLabel and retarget outerExit to it
            LabelNode pubLabel = new LabelNode();
            InsnList pubInsns = new InsnList();
            pubInsns.add(pubLabel);
            pubInsns.add(new FrameNode(
                Opcodes.F_NEW,
                afterFrame.local.size(), afterFrame.local.toArray(new Object[0]),
                afterFrame.stack.size(), afterFrame.stack.toArray(new Object[0])));
            pubInsns.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, cn.name, "oalgo$publishSnowBuild", "()V", false));
            target.instructions.insertBefore(afterInitLabel, pubInsns);
            outerExit.label = pubLabel;

            // Helpers
            {
                MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                    "oalgo$beginSnowBuild", "(Ljava/util/HashSet;)V", null, null);
                m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$snowBuild", "Ljava/lang/ThreadLocal;"));
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, THREAD_LOCAL, "set", "(Ljava/lang/Object;)V", false));
                m.instructions.add(new InsnNode(Opcodes.RETURN));
                cn.methods.add(m);
            }
            {
                MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                    "oalgo$currentSnowBuild", "()Ljava/util/HashSet;", null, null);
                m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$snowBuild", "Ljava/lang/ThreadLocal;"));
                m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, THREAD_LOCAL, "get", "()Ljava/lang/Object;", false));
                m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, HASH_SET));
                m.instructions.add(new InsnNode(Opcodes.ARETURN));
                cn.methods.add(m);
            }
            {
                MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                    "oalgo$publishSnowBuild", "()V", null, null);
                LabelNode lEnd = new LabelNode();
                m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$snowBuild", "Ljava/lang/ThreadLocal;"));
                m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, THREAD_LOCAL, "get", "()Ljava/lang/Object;", false));
                m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, HASH_SET));
                m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
                m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$snowBuild", "Ljava/lang/ThreadLocal;"));
                m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, THREAD_LOCAL, "remove", "()V", false));
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                m.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "snowLayerBlockStates", "Ljava/util/HashSet;"));
                m.instructions.add(lEnd);
                m.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{HASH_SET}, 0, new Object[0]));
                m.instructions.add(new InsnNode(Opcodes.RETURN));
                cn.methods.add(m);
            }
            {
                MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                    "oalgo$getSnowSet", "()Ljava/util/HashSet;", null, null);
                LabelNode lRet = new LabelNode();
                m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "snowLayerBlockStates", "Ljava/util/HashSet;"));
                m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                m.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
                m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$currentSnowBuild", "()Ljava/util/HashSet;", false));
                m.instructions.add(new InsnNode(Opcodes.ARETURN));
                m.instructions.add(lRet);
                m.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{HASH_SET}, 0, new Object[0]));
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                m.instructions.add(new InsnNode(Opcodes.ARETURN));
                cn.methods.add(m);
            }
            modified = true;
        }

        if (modified) {
            changed.add("dh:FullDataToRenderDataTransformer");
            return writeClass(cn);
        }
        already.add("dh:FullDataToRenderDataTransformer");
        return null;
    }

    private static byte[] patchDhHashSetClass(byte[] raw, String label, Set<String> fieldNames,
                                              List<String> changed, List<String> already) {
        ClassNode cn = readClass(raw, 0);
        int replaced = rewriteStaticHashSetCalls(cn, fieldNames);
        if (replaced > 0) {
            changed.add(label + "(sites=" + replaced + ")");
            return writeClass(cn);
        }
        already.add(label);
        return null;
    }

    private static byte[] patchDhPoolList(byte[] raw, List<String> changed, List<String> already) {
        ClassNode cn = readClass(raw, 0);
        requireField(cn, "POOL_LIST", "Ljava/util/ArrayList;");
        int replaced = 0;
        int alreadyCount = 0;
        for (MethodNode mn : cn.methods) {
            if (mn.name.startsWith("oalgo$")) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (!(n instanceof FieldInsnNode fi) || fi.getOpcode() != Opcodes.GETSTATIC) continue;
                if (!cn.name.equals(fi.owner) || !"POOL_LIST".equals(fi.name)) continue;
                AbstractInsnNode cur = nextReal(fi);
                for (int steps = 0; cur != null && steps < 6; steps++, cur = nextReal(cur)) {
                    if (cur instanceof MethodInsnNode mi) {
                        if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL && ARRAY_LIST.equals(mi.owner)) {
                            if ("add".equals(mi.name) && "(Ljava/lang/Object;)Z".equals(mi.desc)) {
                                mi.setOpcode(Opcodes.INVOKESTATIC);
                                mi.owner = cn.name;
                                mi.name = "oalgo$poolAdd";
                                mi.desc = "(Ljava/util/ArrayList;Ljava/lang/Object;)Z";
                                mi.itf = false;
                                replaced++;
                                break;
                            } else if ("size".equals(mi.name) && "()I".equals(mi.desc)) {
                                mi.setOpcode(Opcodes.INVOKESTATIC);
                                mi.owner = cn.name;
                                mi.name = "oalgo$poolSize";
                                mi.desc = "(Ljava/util/ArrayList;)I";
                                mi.itf = false;
                                replaced++;
                                break;
                            } else if ("get".equals(mi.name) && "(I)Ljava/lang/Object;".equals(mi.desc)) {
                                mi.setOpcode(Opcodes.INVOKESTATIC);
                                mi.owner = cn.name;
                                mi.name = "oalgo$poolGet";
                                mi.desc = "(Ljava/util/ArrayList;I)Ljava/lang/Object;";
                                mi.itf = false;
                                replaced++;
                                break;
                            }
                        } else if (mi.getOpcode() == Opcodes.INVOKESTATIC && cn.name.equals(mi.owner)
                                && mi.name.startsWith("oalgo$pool")) {
                            alreadyCount++;
                            break;
                        }
                    }
                }
            }
        }
        if (replaced == 0 && alreadyCount == 0) {
            throw new IllegalStateException("No POOL_LIST call sites found in " + cn.name);
        }
        if (replaced > 0) {
            if (!hasMethod(cn, "oalgo$poolAdd", "(Ljava/util/ArrayList;Ljava/lang/Object;)Z")) {
                MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED,
                    "oalgo$poolAdd", "(Ljava/util/ArrayList;Ljava/lang/Object;)Z", null, null);
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(Ljava/lang/Object;)Z", false));
                m.instructions.add(new InsnNode(Opcodes.IRETURN));
                cn.methods.add(m);
            }
            if (!hasMethod(cn, "oalgo$poolSize", "(Ljava/util/ArrayList;)I")) {
                MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED,
                    "oalgo$poolSize", "(Ljava/util/ArrayList;)I", null, null);
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "size", "()I", false));
                m.instructions.add(new InsnNode(Opcodes.IRETURN));
                cn.methods.add(m);
            }
            if (!hasMethod(cn, "oalgo$poolGet", "(Ljava/util/ArrayList;I)Ljava/lang/Object;")) {
                MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED,
                    "oalgo$poolGet", "(Ljava/util/ArrayList;I)Ljava/lang/Object;", null, null);
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
                m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "get", "(I)Ljava/lang/Object;", false));
                m.instructions.add(new InsnNode(Opcodes.ARETURN));
                cn.methods.add(m);
            }
            changed.add("dh:PhantomArrayListPool(sites=" + replaced + ")");
            return writeClass(cn);
        }
        already.add("dh:PhantomArrayListPool");
        return null;
    }

    private static byte[] readEntry(ZipFile zf, String name) throws IOException {
        ZipEntry ze = zf.getEntry(name);
        if (ze == null) throw new IllegalStateException("Missing entry: " + name);
        try (InputStream is = zf.getInputStream(ze)) {
            return is.readAllBytes();
        }
    }

    private static void rewriteJar(Path inJar, Path outJar, Map<String, byte[]> replacements) throws IOException {
        try (ZipFile zf = new ZipFile(inJar.toFile());
             ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(outJar)))) {
            List<ZipEntry> entries = new ArrayList<>();
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) entries.add(en.nextElement());
            for (ZipEntry ze : entries) {
                String name = ze.getName();
                byte[] rep = replacements.get(name);
                ZipEntry out = new ZipEntry(name);
                out.setTime(ze.getTime());
                if (rep != null) {
                    if (ze.getMethod() == ZipEntry.STORED) {
                        CRC32 crc = new CRC32();
                        crc.update(rep);
                        out.setMethod(ZipEntry.STORED);
                        out.setSize(rep.length);
                        out.setCompressedSize(rep.length);
                        out.setCrc(crc.getValue());
                    } else {
                        out.setMethod(ZipEntry.DEFLATED);
                    }
                    zos.putNextEntry(out);
                    zos.write(rep);
                } else {
                    if (ze.getMethod() == ZipEntry.STORED) {
                        byte[] raw;
                        try (InputStream is = zf.getInputStream(ze)) { raw = is.readAllBytes(); }
                        CRC32 crc = new CRC32();
                        crc.update(raw);
                        out.setMethod(ZipEntry.STORED);
                        out.setSize(raw.length);
                        out.setCompressedSize(raw.length);
                        out.setCrc(crc.getValue());
                        zos.putNextEntry(out);
                        zos.write(raw);
                    } else {
                        out.setMethod(ZipEntry.DEFLATED);
                        zos.putNextEntry(out);
                        try (InputStream is = zf.getInputStream(ze)) { is.transferTo(zos); }
                    }
                }
                zos.closeEntry();
            }
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0]; // check | apply
        String target = args[1]; // iris | dh | seedgen
        Path jar = Path.of(args[2]);
        Map<String, byte[]> reps = new LinkedHashMap<>();
        List<String> changed = new ArrayList<>();
        List<String> already = new ArrayList<>();
        try (ZipFile zf = new ZipFile(jar.toFile())) {
            switch (target) {
                case "iris" -> {
                    String e = "net/irisshaders/iris/mixin/MixinLevelRenderer.class";
                    byte[] out = patchIrisWeather(readEntry(zf, e), changed, already);
                    if (out != null) reps.put(e, out);
                }
                case "seedgen" -> {
                    String e = "mobius/seedrenderer/gpu/ComputeProgram.class";
                    byte[] out = patchSeedGenBarrier(readEntry(zf, e), changed, already);
                    if (out != null) reps.put(e, out);
                }
                case "dh" -> {
                    String e1 = "com/seibel/distanthorizons/core/dataObjects/transformers/FullDataToRenderDataTransformer.class";
                    byte[] o1 = patchDhFullDataToRender(readEntry(zf, e1), changed, already);
                    if (o1 != null) reps.put(e1, o1);
                    String e2 = "com/seibel/distanthorizons/common/wrappers/block/BiomeWrapper.class";
                    byte[] o2 = patchDhHashSetClass(readEntry(zf, e2), "dh:BiomeWrapper",
                        Set.of("BROKEN_RESOURCE_LOCATION_STRINGS"), changed, already);
                    if (o2 != null) reps.put(e2, o2);
                    String e3 = "com/seibel/distanthorizons/common/wrappers/block/BlockStateWrapper.class";
                    byte[] o3 = patchDhHashSetClass(readEntry(zf, e3), "dh:BlockStateWrapper",
                        Set.of("BROKEN_RESOURCE_LOCATIONS"), changed, already);
                    if (o3 != null) reps.put(e3, o3);
                    String e4 = "com/seibel/distanthorizons/common/wrappers/block/ClientBlockStateColorCache.class";
                    byte[] o4 = patchDhHashSetClass(readEntry(zf, e4), "dh:ClientBlockStateColorCache",
                        Set.of("BROKEN_BLOCK_STATES", "BLOCK_STATES_THAT_NEED_LEVEL"), changed, already);
                    if (o4 != null) reps.put(e4, o4);
                    String e5 = "com/seibel/distanthorizons/core/util/objects/pooling/PhantomArrayList/PhantomArrayListPool.class";
                    byte[] o5 = patchDhPoolList(readEntry(zf, e5), changed, already);
                    if (o5 != null) reps.put(e5, o5);
                }
                default -> throw new IllegalArgumentException("Unknown target: " + target);
            }
        }
        if ("check".equals(mode)) {
            if (!reps.isEmpty()) {
                System.out.println("UNPATCHED " + target + " changed=" + changed + " already=" + already);
                System.exit(1);
            }
            System.out.println("PATCHED " + target + " already=" + already);
            return;
        }
        if (reps.isEmpty()) {
            System.out.println("NOOP " + target + " already=" + already);
            return;
        }
        Path tmp = jar.resolveSibling(jar.getFileName().toString() + ".w4s27.tmp");
        rewriteJar(jar, tmp, reps);
        try {
            Files.move(tmp, jar, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } catch (AtomicMoveNotSupportedException ex) {
            Files.move(tmp, jar, StandardCopyOption.REPLACE_EXISTING);
        }
        System.out.println("APPLIED " + target + " changed=" + changed + " already=" + already);
    }
}
"""


def compile_patcher(work_dir: Path, asm_dir: str | None) -> tuple[str, str]:
    jdk = find_jdk_bin()
    javac = str(jdk / ("javac.exe" if os.name == "nt" else "javac"))
    java = str(jdk / ("java.exe" if os.name == "nt" else "java"))
    asm_cp = find_asm_classpath(asm_dir)
    src = work_dir / "PatchW4Slice27.java"
    src.write_text(JAVA_PATCHER_SRC, encoding="utf-8")
    r = subprocess.run([javac, "-cp", asm_cp, str(src)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stdout}\n{r.stderr}")
    return java, f"{asm_cp}{os.pathsep}{work_dir}"


def run_target(java: str, cp: str, mode: str, target: str, jar: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run([java, "-cp", cp, "PatchW4Slice27", mode, target, str(jar)], capture_output=True, text=True)


def run_self_test(java: str, cp: str, target: str, jar: Path, tmp_dir: Path) -> None:
    copy1 = tmp_dir / f"c1_{target}.jar"
    copy2 = tmp_dir / f"c2_{target}.jar"
    neg = tmp_dir / f"neg_{target}.jar"
    shutil.copy2(jar, copy1)
    shutil.copy2(jar, copy2)

    r1 = run_target(java, cp, "apply", target, copy1)
    if r1.returncode != 0:
        raise RuntimeError(f"self-test apply1 failed for {target}: {r1.stdout} {r1.stderr}")
    r2 = run_target(java, cp, "apply", target, copy2)
    if r2.returncode != 0:
        raise RuntimeError(f"self-test apply2 failed for {target}: {r2.stdout} {r2.stderr}")
    h1 = sha256_file(copy1)
    h2 = sha256_file(copy2)
    det = (h1 == h2)

    rc = run_target(java, cp, "check", target, copy1)
    r3 = run_target(java, cp, "apply", target, copy1)
    h3 = sha256_file(copy1)
    idem = (rc.returncode == 0 and r3.returncode == 0 and h1 == h3)

    # Negative test: corrupt/empty zip without expected class must fail non-zero
    with zipfile.ZipFile(neg, "w") as zf:
        zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
    rn = run_target(java, cp, "apply", target, neg)
    neg_ok = (rn.returncode != 0)

    verify_zip_integrity(copy1)
    print(f"SELF_TEST {target}: IDEM={idem} DET={det} NEG={neg_ok} sha={h1}")
    if not (idem and det and neg_ok):
        sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser()
    mode_grp = ap.add_mutually_exclusive_group(required=True)
    mode_grp.add_argument("--apply", action="store_true")
    mode_grp.add_argument("--check", action="store_true")
    mode_grp.add_argument("--self-test", action="store_true")
    ap.add_argument("--target", choices=("iris", "dh", "seedgen", "all"), default="all")
    ap.add_argument("--jar", type=Path, default=None)
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args()

    targets = ["iris", "dh", "seedgen"] if args.target == "all" else [args.target]
    if args.jar is not None and len(targets) != 1:
        ap.error("--jar requires a single --target")

    with tempfile.TemporaryDirectory(prefix="w4s27_") as td:
        tmp_dir = Path(td)
        java, cp = compile_patcher(tmp_dir, args.asm_dir)
        rc = 0
        for t in targets:
            jar = args.jar if args.jar is not None else DEFAULT_JARS[t]
            if not jar.is_file():
                print(f"MISSING_JAR {t}: {jar}", file=sys.stderr)
                return 2
            if args.self_test:
                run_self_test(java, cp, t, jar, tmp_dir)
            else:
                mode = "apply" if args.apply else "check"
                r = run_target(java, cp, mode, t, jar)
                if r.stdout:
                    print(r.stdout.strip())
                if r.stderr:
                    print(r.stderr.strip(), file=sys.stderr)
                if r.returncode != 0:
                    rc = r.returncode
                elif args.apply:
                    verify_zip_integrity(jar)
        return rc


if __name__ == "__main__":
    raise SystemExit(main())
