#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Wave-6 Mobs & Bosses (MC 26.4).

Patches 5 JARs (29 classes incl. 1 generated helper, 37 proven sites; zero COMPUTE_FRAMES):

  1. AlexsCaves-Suite-26.4.jar (18 classes, 19 sites):
     - P0 crash (`UnsupportedOperationException` on fixed-size `NonNullList.withSize`):
       * `AbyssalAltarBlockEntity.clearContent()V`
       * `NuclearFurnaceBlockEntity.clearContent()V`
       * `NuclearFurnaceBlockEntity.loadAdditional(ValueInput)V`
       Replaces `NonNullList.clear()V` with `Collections.fill(list, ItemStack.EMPTY)`.
     - P1 effect-immunity bug (`MobEffectInstance.getEffect() == Holder` instead of
       `Holder.is(Holder)` — 7 entities compare `Holder.Reference` against `DeferredHolder`
       `ACEffectRegistry.MAGNETIZING` / `IRRADIATED`, 9 candy entities compare against
       `MobEffects.HUNGER`):
       * `BoundroidEntity`, `BoundroidWinchEntity`, `FerrouslimeEntity`, `MagnetronEntity`,
         `NotorEntity`, `TeletorEntity` (`ACEffectRegistry.MAGNETIZING`)
       * `GammaroachEntity` (`ACEffectRegistry.IRRADIATED`)
       * `CandicornEntity`, `CaniacEntity`, `CaramelCubeEntity`, `GingerbreadManEntity`,
         `GumWormEntity`, `GumbeeperEntity`, `GummyBearEntity`, `LicowitchEntity`,
         `SweetishFishEntity` (`MobEffects.HUNGER`)
       Replaces `IF_ACMPEQ` with `INVOKEINTERFACE Holder.is(Holder)Z` + `IFNE`.

  2. AlexsMobs-Suite-26.4.jar (5 classes, 5 sites):
     - P0 crash (`UnsupportedOperationException` on fixed-size `NonNullList.withSize`):
       * `TileEntityCapsid.clearContent()V`
       Replaces `NonNullList.clear()V` with `Collections.fill(list, ItemStack.EMPTY)`.
     - P1 effect-immunity bug (`MobEffectInstance.getEffect() != Holder` instead of
       `Holder.is(Holder)`):
       * `EntityBoneSerpent`, `EntityElephant` (`MobEffects.WITHER`)
       * `EntityKomodoDragon`, `EntityRattlesnake` (`MobEffects.POISON`)
       Replaces `IF_ACMPNE` with `INVOKEINTERFACE Holder.is(Holder)Z` + `IFEQ`.

  3. Cataclysm-Suite-26.4.jar (2 classes, 4 sites):
     - P0 crash (`UnsupportedOperationException` on fixed-size `NonNullList.withSize`):
       * `AltarOfAbyss_Block_Entity.clearContent()V` & `loadAdditional(ValueInput)V`
       * `AltarOfFire_Block_Entity.clearContent()V` & `loadAdditional(ValueInput)V`
       Replaces `NonNullList.clear()V` with `Collections.fill(list, ItemStack.EMPTY)`.

  4. mowziesmobs-26.4-1.8.2.jar (1 class, 6 sites):
     - P1 effect sync/cleanup bug (`MobEffectInstance.getEffect() != DeferredHolder`
       in `ServerEventHandler` — `EffectHandler.SUNBLOCK` and `EffectHandler.FROZEN`
       are `DeferredHolder`s, so `!=` against `Holder.Reference` is always true):
       * `onAddPotionEffect(MobEffectEvent$Added)V` (2 sites)
       * `onRemovePotionEffect(MobEffectEvent$Remove)V` (2 sites)
       * `onPotionEffectExpire(MobEffectEvent$Expired)V` (2 sites)
       Replaces `IF_ACMPNE` with `INVOKEINTERFACE Holder.is(Holder)Z` + `IFEQ`.

  5. naturalist-neoforge-26.4-2.0.7.jar (3 classes incl. 1 generated helper, 3 sites):
     - P1 Sodium warning & render perf (`latest.log` `Sodium-VertexConsumerTracker` WARN on
       `AnimatedUVVertexConsumer` — firefly glow layer):
       * `AnimatedUVVertexConsumer`: widen `delegate`, `vScale`, `vOffset` from `private final`
         to package-private `final` (zero behavior change).
       * Emit `OalgoNaturalistSodiumConsumer extends AnimatedUVVertexConsumer implements VertexBufferWriter`
         (remaps `UV0` V coord via `v * vScale + vOffset` in a scratch buffer using `MemoryStack`
         with `MemoryUtil.nmemAlloc` fallback, preserving caller memory, then forwards to
         `VertexBufferWriter.sodium$push`; returns `sodium$tryOf(delegate) != null` from
         `sodium$canUseIntrinsics()`).
       * `FireflyGlowLayer`: add `OALGO$HAS_SODIUM` probe (`Class.forName` with `initialize=false`)
         and `oalgo$wrap(...)` helper replacing `new AnimatedUVVertexConsumer(...)`, keeping
         non-Sodium environments 100% safe without `NoClassDefFoundError`.

Clean audits (untouched): BOMD-Suite-26.4.jar, friendsandfoes-neoforge-5.0.7+mc26.4.jar,
macabre-26.4.jar (kept 100% intact).

Usage:
  py port/tools/patch_w6_mobs_bosses_26_4.py --check <mods_dir>
  py port/tools/patch_w6_mobs_bosses_26_4.py --apply <mods_dir>
  py port/tools/patch_w6_mobs_bosses_26_4.py --self-test <mods_dir>
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import atomic_replace, find_asm_paths, find_java_tool, sha256_file, verify_zip_integrity, write_zip_entry

AC_JAR = "AlexsCaves-Suite-26.4.jar"
AM_JAR = "AlexsMobs-Suite-26.4.jar"
CAT_JAR = "Cataclysm-Suite-26.4.jar"
MM_JAR = "mowziesmobs-26.4-1.8.2.jar"
NAT_JAR = "naturalist-neoforge-26.4-2.0.7.jar"
NAT_ANIM_CLS = "com/crispytwig/naturalist/client/renderer/entity/layers/AnimatedUVVertexConsumer.class"
NAT_FIREFLY_CLS = "com/crispytwig/naturalist/client/renderer/entity/layers/FireflyGlowLayer.class"
NAT_SODIUM_CLS = "com/crispytwig/naturalist/client/renderer/entity/layers/OalgoNaturalistSodiumConsumer.class"

AC_CLEAR_TARGETS = [
    ("com/github/alexmodguy/alexscaves/server/block/blockentity/AbyssalAltarBlockEntity.class", ["clearContent()V"], 1),
    (
        "com/github/alexmodguy/alexscaves/server/block/blockentity/NuclearFurnaceBlockEntity.class",
        ["clearContent()V", "loadAdditional(Lnet/minecraft/world/level/storage/ValueInput;)V"],
        2,
    ),
]

AC_HOLDER_EQ_TARGETS = [
    ("com/github/alexmodguy/alexscaves/server/entity/living/BoundroidEntity.class", "com/github/alexmodguy/alexscaves/server/potion/ACEffectRegistry", "MAGNETIZING"),
    ("com/github/alexmodguy/alexscaves/server/entity/living/BoundroidWinchEntity.class", "com/github/alexmodguy/alexscaves/server/potion/ACEffectRegistry", "MAGNETIZING"),
    ("com/github/alexmodguy/alexscaves/server/entity/living/FerrouslimeEntity.class", "com/github/alexmodguy/alexscaves/server/potion/ACEffectRegistry", "MAGNETIZING"),
    ("com/github/alexmodguy/alexscaves/server/entity/living/MagnetronEntity.class", "com/github/alexmodguy/alexscaves/server/potion/ACEffectRegistry", "MAGNETIZING"),
    ("com/github/alexmodguy/alexscaves/server/entity/living/NotorEntity.class", "com/github/alexmodguy/alexscaves/server/potion/ACEffectRegistry", "MAGNETIZING"),
    ("com/github/alexmodguy/alexscaves/server/entity/living/TeletorEntity.class", "com/github/alexmodguy/alexscaves/server/potion/ACEffectRegistry", "MAGNETIZING"),
    ("com/github/alexmodguy/alexscaves/server/entity/living/GammaroachEntity.class", "com/github/alexmodguy/alexscaves/server/potion/ACEffectRegistry", "IRRADIATED"),
    ("com/github/alexmodguy/alexscaves/server/entity/living/CandicornEntity.class", "net/minecraft/world/effect/MobEffects", "HUNGER"),
    ("com/github/alexmodguy/alexscaves/server/entity/living/CaniacEntity.class", "net/minecraft/world/effect/MobEffects", "HUNGER"),
    ("com/github/alexmodguy/alexscaves/server/entity/living/CaramelCubeEntity.class", "net/minecraft/world/effect/MobEffects", "HUNGER"),
    ("com/github/alexmodguy/alexscaves/server/entity/living/GingerbreadManEntity.class", "net/minecraft/world/effect/MobEffects", "HUNGER"),
    ("com/github/alexmodguy/alexscaves/server/entity/living/GumWormEntity.class", "net/minecraft/world/effect/MobEffects", "HUNGER"),
    ("com/github/alexmodguy/alexscaves/server/entity/living/GumbeeperEntity.class", "net/minecraft/world/effect/MobEffects", "HUNGER"),
    ("com/github/alexmodguy/alexscaves/server/entity/living/GummyBearEntity.class", "net/minecraft/world/effect/MobEffects", "HUNGER"),
    ("com/github/alexmodguy/alexscaves/server/entity/living/LicowitchEntity.class", "net/minecraft/world/effect/MobEffects", "HUNGER"),
    ("com/github/alexmodguy/alexscaves/server/entity/living/SweetishFishEntity.class", "net/minecraft/world/effect/MobEffects", "HUNGER"),
]

AM_CLEAR_TARGETS = [
    ("com/github/alexthe666/alexsmobs/tileentity/TileEntityCapsid.class", ["clearContent()V"], 1),
]

AM_HOLDER_NE_TARGETS = [
    ("com/github/alexthe666/alexsmobs/entity/EntityBoneSerpent.class", "net/minecraft/world/effect/MobEffects", "WITHER"),
    ("com/github/alexthe666/alexsmobs/entity/EntityElephant.class", "net/minecraft/world/effect/MobEffects", "WITHER"),
    ("com/github/alexthe666/alexsmobs/entity/EntityKomodoDragon.class", "net/minecraft/world/effect/MobEffects", "POISON"),
    ("com/github/alexthe666/alexsmobs/entity/EntityRattlesnake.class", "net/minecraft/world/effect/MobEffects", "POISON"),
]

CAT_CLEAR_TARGETS = [
    (
        "com/github/L_Ender/cataclysm/blockentities/AltarOfAbyss_Block_Entity.class",
        ["clearContent()V", "loadAdditional(Lnet/minecraft/world/level/storage/ValueInput;)V"],
        2,
    ),
    (
        "com/github/L_Ender/cataclysm/blockentities/AltarOfFire_Block_Entity.class",
        ["clearContent()V", "loadAdditional(Lnet/minecraft/world/level/storage/ValueInput;)V"],
        2,
    ),
]

MM_SERVER_HANDLER = "com/bobmowzie/mowziesmobs/server/ServerEventHandler.class"

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchW6MobsBosses {
    static void verifyBytes(String label, byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(new CheckClassAdapter(cn, true), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : cn.methods) {
            if (m.instructions == null || m.instructions.size() == 0) continue;
            try {
                analyzer.analyze(cn.name, m);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException("BasicVerifier failed on " + label + "#" + m.name + m.desc + ": " + ex.getMessage(), ex);
            }
        }
    }

    static byte[] writeClass(ClassNode cn, String label) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyBytes(label, out);
        return out;
    }

    static int[] patchNnlClear(Path inPath, Path outPath, boolean checkOnly, Set<String> methods, int expected, String label) throws Exception {
        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        int pending = 0;
        int already = 0;
        for (MethodNode m : cn.methods) {
            if (!methods.contains(m.name + m.desc)) continue;
            AbstractInsnNode[] insns = m.instructions.toArray();
            for (int i = 0; i < insns.length; i++) {
                if (insns[i] instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals("net/minecraft/core/NonNullList")
                    && mi.name.equals("clear")
                    && mi.desc.equals("()V")) {
                    pending++;
                    if (!checkOnly) {
                        FieldInsnNode emptyItem = new FieldInsnNode(
                            Opcodes.GETSTATIC,
                            "net/minecraft/world/item/ItemStack",
                            "EMPTY",
                            "Lnet/minecraft/world/item/ItemStack;"
                        );
                        MethodInsnNode fillCall = new MethodInsnNode(
                            Opcodes.INVOKESTATIC,
                            "java/util/Collections",
                            "fill",
                            "(Ljava/util/List;Ljava/lang/Object;)V",
                            false
                        );
                        m.instructions.insertBefore(mi, emptyItem);
                        m.instructions.set(mi, fillCall);
                    }
                } else if (i + 1 < insns.length
                    && insns[i] instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETSTATIC
                    && fi.owner.equals("net/minecraft/world/item/ItemStack")
                    && fi.name.equals("EMPTY")
                    && fi.desc.equals("Lnet/minecraft/world/item/ItemStack;")
                    && insns[i + 1] instanceof MethodInsnNode mi2
                    && mi2.getOpcode() == Opcodes.INVOKESTATIC
                    && mi2.owner.equals("java/util/Collections")
                    && mi2.name.equals("fill")
                    && mi2.desc.equals("(Ljava/util/List;Ljava/lang/Object;)V")) {
                    already++;
                }
            }
        }
        if (pending == 0 && already == expected) {
            verifyBytes(label, raw);
            return new int[]{0, already};
        }
        if (pending != expected) {
            throw new IllegalStateException(label + ": expected " + expected + " NonNullList.clear() sites, got pending=" + pending + " already=" + already);
        }
        if (!checkOnly) {
            Files.write(outPath, writeClass(cn, label));
        }
        return new int[]{pending, already};
    }

    static boolean isGetEffect(AbstractInsnNode n) {
        return n instanceof MethodInsnNode mi
            && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
            && mi.owner.equals("net/minecraft/world/effect/MobEffectInstance")
            && mi.name.equals("getEffect")
            && mi.desc.equals("()Lnet/minecraft/core/Holder;");
    }

    static boolean isTargetField(AbstractInsnNode n, String owner, Set<String> names, String desc) {
        return n instanceof FieldInsnNode fi
            && fi.getOpcode() == Opcodes.GETSTATIC
            && fi.owner.equals(owner)
            && names.contains(fi.name)
            && fi.desc.equals(desc);
    }

    static int[] patchHolderCmp(Path inPath, Path outPath, boolean checkOnly, Set<String> methods,
                                String fieldOwner, Set<String> fieldNames, String fieldDesc,
                                boolean negate, int expected, String label) throws Exception {
        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        int origJump = negate ? Opcodes.IF_ACMPNE : Opcodes.IF_ACMPEQ;
        int newJump = negate ? Opcodes.IFEQ : Opcodes.IFNE;
        int pending = 0;
        int already = 0;
        for (MethodNode m : cn.methods) {
            if (!methods.contains(m.name + m.desc)) continue;
            AbstractInsnNode[] insns = m.instructions.toArray();
            for (int i = 0; i + 3 < insns.length; i++) {
                if (!isGetEffect(insns[i]) || !isTargetField(insns[i + 1], fieldOwner, fieldNames, fieldDesc)) {
                    continue;
                }
                if (insns[i + 2] instanceof JumpInsnNode ji && ji.getOpcode() == origJump) {
                    pending++;
                    if (!checkOnly) {
                        LabelNode target = ji.label;
                        MethodInsnNode isCall = new MethodInsnNode(
                            Opcodes.INVOKEINTERFACE,
                            "net/minecraft/core/Holder",
                            "is",
                            "(Lnet/minecraft/core/Holder;)Z",
                            true
                        );
                        m.instructions.set(ji, isCall);
                        m.instructions.insert(isCall, new JumpInsnNode(newJump, target));
                    }
                } else if (insns[i + 2] instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && mi.owner.equals("net/minecraft/core/Holder")
                    && mi.name.equals("is")
                    && mi.desc.equals("(Lnet/minecraft/core/Holder;)Z")
                    && mi.itf
                    && insns[i + 3] instanceof JumpInsnNode j2
                    && j2.getOpcode() == newJump) {
                    already++;
                }
            }
        }
        if (pending == 0 && already == expected) {
            verifyBytes(label, raw);
            return new int[]{0, already};
        }
        if (pending != expected) {
            throw new IllegalStateException(label + ": expected " + expected + " Holder compare sites, got pending=" + pending + " already=" + already);
        }
        if (!checkOnly) {
            Files.write(outPath, writeClass(cn, label));
        }
        return new int[]{pending, already};
    }

    static int[] patchNatAnim(Path inPath, Path outPath, boolean checkOnly, String label) throws Exception {
        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        int pending = 0;
        int already = 0;
        Set<String> fields = new HashSet<>(Arrays.asList("delegate", "vScale", "vOffset"));
        for (FieldNode f : cn.fields) {
            if (!fields.contains(f.name)) continue;
            if ((f.access & Opcodes.ACC_PRIVATE) != 0) {
                pending++;
                if (!checkOnly) {
                    f.access &= ~Opcodes.ACC_PRIVATE;
                }
            } else {
                already++;
            }
        }
        if (pending + already != 3) {
            throw new IllegalStateException(label + ": expected 3 fields (delegate,vScale,vOffset), got pending=" + pending + " already=" + already);
        }
        if (pending == 0) {
            verifyBytes(label, raw);
            return new int[]{0, already};
        }
        if (!checkOnly) {
            Files.write(outPath, writeClass(cn, label));
        }
        return new int[]{pending, already};
    }

    static byte[] buildNatSodiumHelper(int classVersion) {
        String self = "com/crispytwig/naturalist/client/renderer/entity/layers/OalgoNaturalistSodiumConsumer";
        String base = "com/crispytwig/naturalist/client/renderer/entity/layers/AnimatedUVVertexConsumer";
        String vbw = "net/caffeinemc/mods/sodium/api/vertex/buffer/VertexBufferWriter";
        String vc = "com/mojang/blaze3d/vertex/VertexConsumer";
        String ms = "org/lwjgl/system/MemoryStack";
        String mu = "org/lwjgl/system/MemoryUtil";
        String vf = "com/mojang/blaze3d/vertex/VertexFormat";
        String vfe = "com/mojang/blaze3d/vertex/VertexFormatElement";
        String dvf = "com/mojang/blaze3d/vertex/DefaultVertexFormat";
        String gf = "com/mojang/renderpearl/api/GpuFormat";

        ClassNode cn = new ClassNode();
        cn.visit(classVersion, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER, self, null, base, new String[]{vbw});

        // Constructor: (VertexConsumer, int, int)V
        MethodVisitor init = cn.visitMethod(Opcodes.ACC_PUBLIC, "<init>", "(L" + vc + ";II)V", null, null);
        init.visitCode();
        init.visitVarInsn(Opcodes.ALOAD, 0);
        init.visitVarInsn(Opcodes.ALOAD, 1);
        init.visitVarInsn(Opcodes.ILOAD, 2);
        init.visitVarInsn(Opcodes.ILOAD, 3);
        init.visitMethodInsn(Opcodes.INVOKESPECIAL, base, "<init>", "(L" + vc + ";II)V", false);
        init.visitInsn(Opcodes.RETURN);
        init.visitMaxs(4, 4);
        init.visitEnd();

        // Factory: create(VertexConsumer, int, int)AnimatedUVVertexConsumer
        MethodVisitor fac = cn.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "create", "(L" + vc + ";II)L" + base + ";", null, null);
        fac.visitCode();
        fac.visitTypeInsn(Opcodes.NEW, self);
        fac.visitInsn(Opcodes.DUP);
        fac.visitVarInsn(Opcodes.ALOAD, 0);
        fac.visitVarInsn(Opcodes.ILOAD, 1);
        fac.visitVarInsn(Opcodes.ILOAD, 2);
        fac.visitMethodInsn(Opcodes.INVOKESPECIAL, self, "<init>", "(L" + vc + ";II)V", false);
        fac.visitInsn(Opcodes.ARETURN);
        fac.visitMaxs(5, 3);
        fac.visitEnd();

        // sodium$canUseIntrinsics()Z
        MethodVisitor cui = cn.visitMethod(Opcodes.ACC_PUBLIC, "sodium$canUseIntrinsics", "()Z", null, null);
        cui.visitCode();
        cui.visitVarInsn(Opcodes.ALOAD, 0);
        cui.visitFieldInsn(Opcodes.GETFIELD, base, "delegate", "L" + vc + ";");
        cui.visitMethodInsn(Opcodes.INVOKESTATIC, vbw, "sodium$tryOf", "(L" + vc + ";)L" + vbw + ";", true);
        Label lNull = new Label();
        Label lEnd = new Label();
        cui.visitJumpInsn(Opcodes.IFNULL, lNull);
        cui.visitInsn(Opcodes.ICONST_1);
        cui.visitJumpInsn(Opcodes.GOTO, lEnd);
        cui.visitLabel(lNull);
        cui.visitFrame(Opcodes.F_NEW, 1, new Object[]{self}, 0, new Object[]{});
        cui.visitInsn(Opcodes.ICONST_0);
        cui.visitLabel(lEnd);
        cui.visitFrame(Opcodes.F_NEW, 1, new Object[]{self}, 1, new Object[]{Opcodes.INTEGER});
        cui.visitInsn(Opcodes.IRETURN);
        cui.visitMaxs(2, 1);
        cui.visitEnd();

        // sodium$push(MemoryStack stack, long ptr, int count, VertexFormat format)V
        // locals: 0=this, 1=stack, 2..3=ptr, 4=count, 5=format, 6=writer, 7=uv0,
        //         8=stride, 9=uvVOff, 10..11=totalBytes, 12=mark, 13=heap, 14..15=copyPtr,
        //         16..17=addr, 18=scale, 19=offset, 20=i, 21=ex
        MethodVisitor push = cn.visitMethod(Opcodes.ACC_PUBLIC, "sodium$push", "(L" + ms + ";JIL" + vf + ";)V", null, null);
        push.visitCode();
        push.visitVarInsn(Opcodes.ALOAD, 0);
        push.visitFieldInsn(Opcodes.GETFIELD, base, "delegate", "L" + vc + ";");
        push.visitMethodInsn(Opcodes.INVOKESTATIC, vbw, "sodium$tryOf", "(L" + vc + ";)L" + vbw + ";", true);
        push.visitVarInsn(Opcodes.ASTORE, 6);
        Label lHasWriter = new Label();
        push.visitVarInsn(Opcodes.ALOAD, 6);
        push.visitJumpInsn(Opcodes.IFNONNULL, lHasWriter);
        push.visitInsn(Opcodes.RETURN);

        push.visitLabel(lHasWriter);
        push.visitFrame(Opcodes.F_NEW, 6, new Object[]{self, ms, Opcodes.LONG, Opcodes.INTEGER, vf, vbw}, 0, new Object[]{});
        Label lPositive = new Label();
        push.visitVarInsn(Opcodes.ILOAD, 4);
        push.visitJumpInsn(Opcodes.IFGT, lPositive);
        push.visitVarInsn(Opcodes.ALOAD, 6);
        push.visitVarInsn(Opcodes.ALOAD, 1);
        push.visitVarInsn(Opcodes.LLOAD, 2);
        push.visitVarInsn(Opcodes.ILOAD, 4);
        push.visitVarInsn(Opcodes.ALOAD, 5);
        push.visitMethodInsn(Opcodes.INVOKEINTERFACE, vbw, "sodium$push", "(L" + ms + ";JIL" + vf + ";)V", true);
        push.visitInsn(Opcodes.RETURN);

        push.visitLabel(lPositive);
        push.visitFrame(Opcodes.F_NEW, 6, new Object[]{self, ms, Opcodes.LONG, Opcodes.INTEGER, vf, vbw}, 0, new Object[]{});
        push.visitVarInsn(Opcodes.ALOAD, 5);
        push.visitFieldInsn(Opcodes.GETSTATIC, dvf, "UV0_SEMANTIC_NAME", "Ljava/lang/String;");
        push.visitMethodInsn(Opcodes.INVOKEVIRTUAL, vf, "getElement", "(Ljava/lang/String;)L" + vfe + ";", false);
        push.visitVarInsn(Opcodes.ASTORE, 7);
        Label lForward = new Label();
        Label lDoRemap = new Label();
        push.visitVarInsn(Opcodes.ALOAD, 7);
        push.visitJumpInsn(Opcodes.IFNULL, lForward);
        push.visitVarInsn(Opcodes.ALOAD, 7);
        push.visitMethodInsn(Opcodes.INVOKEVIRTUAL, vfe, "format", "()L" + gf + ";", false);
        push.visitFieldInsn(Opcodes.GETSTATIC, gf, "RG32_FLOAT", "L" + gf + ";");
        push.visitJumpInsn(Opcodes.IF_ACMPEQ, lDoRemap);

        push.visitLabel(lForward);
        push.visitFrame(Opcodes.F_NEW, 7, new Object[]{self, ms, Opcodes.LONG, Opcodes.INTEGER, vf, vbw, vfe}, 0, new Object[]{});
        push.visitVarInsn(Opcodes.ALOAD, 6);
        push.visitVarInsn(Opcodes.ALOAD, 1);
        push.visitVarInsn(Opcodes.LLOAD, 2);
        push.visitVarInsn(Opcodes.ILOAD, 4);
        push.visitVarInsn(Opcodes.ALOAD, 5);
        push.visitMethodInsn(Opcodes.INVOKEINTERFACE, vbw, "sodium$push", "(L" + ms + ";JIL" + vf + ";)V", true);
        push.visitInsn(Opcodes.RETURN);

        push.visitLabel(lDoRemap);
        push.visitFrame(Opcodes.F_NEW, 7, new Object[]{self, ms, Opcodes.LONG, Opcodes.INTEGER, vf, vbw, vfe}, 0, new Object[]{});
        push.visitVarInsn(Opcodes.ALOAD, 5);
        push.visitMethodInsn(Opcodes.INVOKEVIRTUAL, vf, "getVertexSize", "()I", false);
        push.visitVarInsn(Opcodes.ISTORE, 8);
        push.visitVarInsn(Opcodes.ALOAD, 7);
        push.visitMethodInsn(Opcodes.INVOKEVIRTUAL, vfe, "offset", "()I", false);
        push.visitInsn(Opcodes.ICONST_4);
        push.visitInsn(Opcodes.IADD);
        push.visitVarInsn(Opcodes.ISTORE, 9);
        // totalBytes = (long) count * (long) stride
        push.visitVarInsn(Opcodes.ILOAD, 4);
        push.visitInsn(Opcodes.I2L);
        push.visitVarInsn(Opcodes.ILOAD, 8);
        push.visitInsn(Opcodes.I2L);
        push.visitInsn(Opcodes.LMUL);
        push.visitVarInsn(Opcodes.LSTORE, 10);
        // mark = stack.getPointer()
        push.visitVarInsn(Opcodes.ALOAD, 1);
        push.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ms, "getPointer", "()I", false);
        push.visitVarInsn(Opcodes.ISTORE, 12);
        // heap = (totalBytes > 16384L) || (totalBytes > (long) mark - 64L)
        Label lSetHeap = new Label();
        Label lUseStack = new Label();
        Label lAllocDone = new Label();
        push.visitVarInsn(Opcodes.LLOAD, 10);
        push.visitLdcInsn(16384L);
        push.visitInsn(Opcodes.LCMP);
        push.visitJumpInsn(Opcodes.IFGT, lSetHeap);
        push.visitVarInsn(Opcodes.LLOAD, 10);
        push.visitVarInsn(Opcodes.ILOAD, 12);
        push.visitInsn(Opcodes.I2L);
        push.visitLdcInsn(64L);
        push.visitInsn(Opcodes.LSUB);
        push.visitInsn(Opcodes.LCMP);
        push.visitJumpInsn(Opcodes.IFLE, lUseStack);

        push.visitLabel(lSetHeap);
        push.visitFrame(Opcodes.F_NEW, 11, new Object[]{self, ms, Opcodes.LONG, Opcodes.INTEGER, vf, vbw, vfe, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG, Opcodes.INTEGER}, 0, new Object[]{});
        push.visitInsn(Opcodes.ICONST_1);
        push.visitVarInsn(Opcodes.ISTORE, 13);
        push.visitVarInsn(Opcodes.LLOAD, 10);
        push.visitMethodInsn(Opcodes.INVOKESTATIC, mu, "nmemAlloc", "(J)J", false);
        push.visitVarInsn(Opcodes.LSTORE, 14);
        push.visitJumpInsn(Opcodes.GOTO, lAllocDone);

        push.visitLabel(lUseStack);
        push.visitFrame(Opcodes.F_NEW, 11, new Object[]{self, ms, Opcodes.LONG, Opcodes.INTEGER, vf, vbw, vfe, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG, Opcodes.INTEGER}, 0, new Object[]{});
        push.visitInsn(Opcodes.ICONST_0);
        push.visitVarInsn(Opcodes.ISTORE, 13);
        push.visitVarInsn(Opcodes.ALOAD, 1);
        push.visitVarInsn(Opcodes.LLOAD, 10);
        push.visitInsn(Opcodes.L2I);
        push.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ms, "nmalloc", "(I)J", false);
        push.visitVarInsn(Opcodes.LSTORE, 14);

        push.visitLabel(lAllocDone);
        push.visitFrame(Opcodes.F_NEW, 13, new Object[]{self, ms, Opcodes.LONG, Opcodes.INTEGER, vf, vbw, vfe, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG}, 0, new Object[]{});
        Label lTryStart = new Label();
        Label lTryEnd = new Label();
        Label lCatch = new Label();
        Label lFreeDone = new Label();
        Label lStackFree = new Label();
        push.visitTryCatchBlock(lTryStart, lTryEnd, lCatch, null);

        push.visitLabel(lTryStart);
        // MemoryUtil.memCopy(ptr, copyPtr, totalBytes)
        push.visitVarInsn(Opcodes.LLOAD, 2);
        push.visitVarInsn(Opcodes.LLOAD, 14);
        push.visitVarInsn(Opcodes.LLOAD, 10);
        push.visitMethodInsn(Opcodes.INVOKESTATIC, mu, "memCopy", "(JJJ)V", false);
        // addr = copyPtr + uvVOff
        push.visitVarInsn(Opcodes.LLOAD, 14);
        push.visitVarInsn(Opcodes.ILOAD, 9);
        push.visitInsn(Opcodes.I2L);
        push.visitInsn(Opcodes.LADD);
        push.visitVarInsn(Opcodes.LSTORE, 16);
        // scale = this.vScale; offset = this.vOffset;
        push.visitVarInsn(Opcodes.ALOAD, 0);
        push.visitFieldInsn(Opcodes.GETFIELD, base, "vScale", "F");
        push.visitVarInsn(Opcodes.FSTORE, 18);
        push.visitVarInsn(Opcodes.ALOAD, 0);
        push.visitFieldInsn(Opcodes.GETFIELD, base, "vOffset", "F");
        push.visitVarInsn(Opcodes.FSTORE, 19);
        // for (int i = 0; i < count; i++, addr += stride)
        push.visitInsn(Opcodes.ICONST_0);
        push.visitVarInsn(Opcodes.ISTORE, 20);
        Label lLoop = new Label();
        Label lLoopEnd = new Label();
        push.visitLabel(lLoop);
        push.visitFrame(Opcodes.F_NEW, 17, new Object[]{self, ms, Opcodes.LONG, Opcodes.INTEGER, vf, vbw, vfe, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG, Opcodes.LONG, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.INTEGER}, 0, new Object[]{});
        push.visitVarInsn(Opcodes.ILOAD, 20);
        push.visitVarInsn(Opcodes.ILOAD, 4);
        push.visitJumpInsn(Opcodes.IF_ICMPGE, lLoopEnd);
        push.visitVarInsn(Opcodes.LLOAD, 16);
        push.visitVarInsn(Opcodes.LLOAD, 16);
        push.visitMethodInsn(Opcodes.INVOKESTATIC, mu, "memGetFloat", "(J)F", false);
        push.visitVarInsn(Opcodes.FLOAD, 18);
        push.visitInsn(Opcodes.FMUL);
        push.visitVarInsn(Opcodes.FLOAD, 19);
        push.visitInsn(Opcodes.FADD);
        push.visitMethodInsn(Opcodes.INVOKESTATIC, mu, "memPutFloat", "(JF)V", false);
        push.visitVarInsn(Opcodes.LLOAD, 16);
        push.visitVarInsn(Opcodes.ILOAD, 8);
        push.visitInsn(Opcodes.I2L);
        push.visitInsn(Opcodes.LADD);
        push.visitVarInsn(Opcodes.LSTORE, 16);
        push.visitIincInsn(20, 1);
        push.visitJumpInsn(Opcodes.GOTO, lLoop);

        push.visitLabel(lLoopEnd);
        push.visitFrame(Opcodes.F_NEW, 17, new Object[]{self, ms, Opcodes.LONG, Opcodes.INTEGER, vf, vbw, vfe, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG, Opcodes.LONG, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.INTEGER}, 0, new Object[]{});
        push.visitVarInsn(Opcodes.ALOAD, 6);
        push.visitVarInsn(Opcodes.ALOAD, 1);
        push.visitVarInsn(Opcodes.LLOAD, 14);
        push.visitVarInsn(Opcodes.ILOAD, 4);
        push.visitVarInsn(Opcodes.ALOAD, 5);
        push.visitMethodInsn(Opcodes.INVOKEINTERFACE, vbw, "sodium$push", "(L" + ms + ";JIL" + vf + ";)V", true);
        push.visitLabel(lTryEnd);

        // Normal finally cleanup
        push.visitVarInsn(Opcodes.ILOAD, 13);
        push.visitJumpInsn(Opcodes.IFEQ, lStackFree);
        push.visitVarInsn(Opcodes.LLOAD, 14);
        push.visitMethodInsn(Opcodes.INVOKESTATIC, mu, "nmemFree", "(J)V", false);
        push.visitJumpInsn(Opcodes.GOTO, lFreeDone);
        push.visitLabel(lStackFree);
        push.visitFrame(Opcodes.F_NEW, 13, new Object[]{self, ms, Opcodes.LONG, Opcodes.INTEGER, vf, vbw, vfe, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG}, 0, new Object[]{});
        push.visitVarInsn(Opcodes.ALOAD, 1);
        push.visitVarInsn(Opcodes.ILOAD, 12);
        push.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ms, "setPointer", "(I)V", false);
        push.visitLabel(lFreeDone);
        push.visitFrame(Opcodes.F_NEW, 13, new Object[]{self, ms, Opcodes.LONG, Opcodes.INTEGER, vf, vbw, vfe, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG}, 0, new Object[]{});
        push.visitInsn(Opcodes.RETURN);

        // Exception finally cleanup
        push.visitLabel(lCatch);
        push.visitFrame(Opcodes.F_NEW, 13, new Object[]{self, ms, Opcodes.LONG, Opcodes.INTEGER, vf, vbw, vfe, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG}, 1, new Object[]{"java/lang/Throwable"});
        push.visitVarInsn(Opcodes.ASTORE, 21);
        Label lCatchStack = new Label();
        Label lCatchThrow = new Label();
        push.visitVarInsn(Opcodes.ILOAD, 13);
        push.visitJumpInsn(Opcodes.IFEQ, lCatchStack);
        push.visitVarInsn(Opcodes.LLOAD, 14);
        push.visitMethodInsn(Opcodes.INVOKESTATIC, mu, "nmemFree", "(J)V", false);
        push.visitJumpInsn(Opcodes.GOTO, lCatchThrow);
        push.visitLabel(lCatchStack);
        push.visitFrame(Opcodes.F_NEW, 19, new Object[]{self, ms, Opcodes.LONG, Opcodes.INTEGER, vf, vbw, vfe, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, "java/lang/Throwable"}, 0, new Object[]{});
        push.visitVarInsn(Opcodes.ALOAD, 1);
        push.visitVarInsn(Opcodes.ILOAD, 12);
        push.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ms, "setPointer", "(I)V", false);
        push.visitLabel(lCatchThrow);
        push.visitFrame(Opcodes.F_NEW, 19, new Object[]{self, ms, Opcodes.LONG, Opcodes.INTEGER, vf, vbw, vfe, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, "java/lang/Throwable"}, 0, new Object[]{});
        push.visitVarInsn(Opcodes.ALOAD, 21);
        push.visitInsn(Opcodes.ATHROW);

        push.visitMaxs(0, 0);
        push.visitEnd();
        cn.visitEnd();
        return writeClass(cn, self);
    }

    static int[] patchNatFirefly(Path inPath, Path outPath, Path helperOut, boolean checkOnly, String label) throws Exception {
        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        String self = "com/crispytwig/naturalist/client/renderer/entity/layers/FireflyGlowLayer";
        String anim = "com/crispytwig/naturalist/client/renderer/entity/layers/AnimatedUVVertexConsumer";
        String vc = "com/mojang/blaze3d/vertex/VertexConsumer";
        String sodiumHelper = "com/crispytwig/naturalist/client/renderer/entity/layers/OalgoNaturalistSodiumConsumer";

        boolean hasFlag = false;
        boolean hasDetect = false;
        boolean hasWrap = false;
        for (FieldNode f : cn.fields) {
            if (f.name.equals("OALGO$HAS_SODIUM")) hasFlag = true;
        }
        for (MethodNode m : cn.methods) {
            if (m.name.equals("oalgo$detectSodium")) hasDetect = true;
            if (m.name.equals("oalgo$wrap")) hasWrap = true;
        }
        int pending = 0;
        int already = 0;
        boolean hasHelperOnDisk = Files.exists(helperOut) && Files.size(helperOut) > 0;
        if (!hasFlag || !hasDetect || !hasWrap) {
            pending++;
        } else {
            already++;
        }
        // Check call site in lambda$submitAnimated$0
        boolean sitePending = false;
        boolean siteAlready = false;
        for (MethodNode m : cn.methods) {
            if (!m.name.equals("lambda$submitAnimated$0")) continue;
            AbstractInsnNode[] insns = m.instructions.toArray();
            for (int i = 0; i < insns.length; i++) {
                if (insns[i] instanceof TypeInsnNode ti
                    && ti.getOpcode() == Opcodes.NEW
                    && ti.desc.equals(anim)
                    && i + 1 < insns.length
                    && insns[i + 1].getOpcode() == Opcodes.DUP) {
                    // Find matching INVOKESPECIAL anim.<init>
                    for (int j = i + 2; j < Math.min(insns.length, i + 10); j++) {
                        if (insns[j] instanceof MethodInsnNode mi
                            && mi.getOpcode() == Opcodes.INVOKESPECIAL
                            && mi.owner.equals(anim)
                            && mi.name.equals("<init>")
                            && mi.desc.equals("(L" + vc + ";II)V")) {
                            sitePending = true;
                            if (!checkOnly) {
                                m.instructions.remove(ti);
                                m.instructions.remove(insns[i + 1]);
                                m.instructions.set(mi, new MethodInsnNode(
                                    Opcodes.INVOKESTATIC,
                                    self,
                                    "oalgo$wrap",
                                    "(L" + vc + ";II)L" + anim + ";",
                                    false
                                ));
                            }
                            break;
                        }
                    }
                } else if (insns[i] instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals(self)
                    && mi.name.equals("oalgo$wrap")
                    && mi.desc.equals("(L" + vc + ";II)L" + anim + ";")) {
                    siteAlready = true;
                }
            }
        }
        if (sitePending) pending++;
        else if (siteAlready) already++;
        else throw new IllegalStateException(label + ": AnimatedUVVertexConsumer call site not found");

        if (!hasHelperOnDisk) pending++;
        else already++;

        if (pending == 0) {
            verifyBytes(label, raw);
            verifyBytes(sodiumHelper, Files.readAllBytes(helperOut));
            return new int[]{0, already};
        }
        if (!checkOnly) {
            if (!hasFlag) {
                cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "OALGO$HAS_SODIUM", "Z", null, null));
            }
            if (!hasDetect) {
                MethodNode dm = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$detectSodium", "()Z", null, null);
                Label t0 = new Label(), t1 = new Label(), h0 = new Label();
                dm.visitTryCatchBlock(t0, t1, h0, "java/lang/Throwable");
                dm.visitLabel(t0);
                dm.visitLdcInsn("net.caffeinemc.mods.sodium.api.vertex.buffer.VertexBufferWriter");
                dm.visitInsn(Opcodes.ICONST_0);
                dm.visitLdcInsn(Type.getObjectType(self));
                dm.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getClassLoader", "()Ljava/lang/ClassLoader;", false);
                dm.visitMethodInsn(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;ZLjava/lang/ClassLoader;)Ljava/lang/Class;", false);
                dm.visitInsn(Opcodes.POP);
                dm.visitInsn(Opcodes.ICONST_1);
                dm.visitLabel(t1);
                dm.visitInsn(Opcodes.IRETURN);
                dm.visitLabel(h0);
                dm.visitFrame(Opcodes.F_NEW, 0, new Object[]{}, 1, new Object[]{"java/lang/Throwable"});
                dm.visitInsn(Opcodes.POP);
                dm.visitInsn(Opcodes.ICONST_0);
                dm.visitInsn(Opcodes.IRETURN);
                dm.visitMaxs(3, 0);
                cn.methods.add(dm);
            }
            if (!hasWrap) {
                MethodNode wm = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$wrap", "(L" + vc + ";II)L" + anim + ";", null, null);
                Label lFallback = new Label();
                wm.visitFieldInsn(Opcodes.GETSTATIC, self, "OALGO$HAS_SODIUM", "Z");
                wm.visitJumpInsn(Opcodes.IFEQ, lFallback);
                wm.visitVarInsn(Opcodes.ALOAD, 0);
                wm.visitVarInsn(Opcodes.ILOAD, 1);
                wm.visitVarInsn(Opcodes.ILOAD, 2);
                wm.visitMethodInsn(Opcodes.INVOKESTATIC, sodiumHelper, "create", "(L" + vc + ";II)L" + anim + ";", false);
                wm.visitInsn(Opcodes.ARETURN);
                wm.visitLabel(lFallback);
                wm.visitFrame(Opcodes.F_NEW, 3, new Object[]{vc, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{});
                wm.visitTypeInsn(Opcodes.NEW, anim);
                wm.visitInsn(Opcodes.DUP);
                wm.visitVarInsn(Opcodes.ALOAD, 0);
                wm.visitVarInsn(Opcodes.ILOAD, 1);
                wm.visitVarInsn(Opcodes.ILOAD, 2);
                wm.visitMethodInsn(Opcodes.INVOKESPECIAL, anim, "<init>", "(L" + vc + ";II)V", false);
                wm.visitInsn(Opcodes.ARETURN);
                wm.visitMaxs(5, 3);
                cn.methods.add(wm);
            }
            // Initialize OALGO$HAS_SODIUM in <clinit>
            if (!hasFlag) {
                for (MethodNode m : cn.methods) {
                    if (!m.name.equals("<clinit>")) continue;
                    AbstractInsnNode lastRet = null;
                    for (AbstractInsnNode n : m.instructions) {
                        if (n.getOpcode() == Opcodes.RETURN) lastRet = n;
                    }
                    if (lastRet == null) throw new IllegalStateException(label + ": <clinit> missing RETURN");
                    m.instructions.insertBefore(lastRet, new MethodInsnNode(Opcodes.INVOKESTATIC, self, "oalgo$detectSodium", "()Z", false));
                    m.instructions.insertBefore(lastRet, new FieldInsnNode(Opcodes.PUTSTATIC, self, "OALGO$HAS_SODIUM", "Z"));
                }
            }
            Files.write(outPath, writeClass(cn, label));
            Files.write(helperOut, buildNatSodiumHelper(cn.version));
        }
        return new int[]{pending, already};
    }

    public static void main(String[] args) throws Exception {
        // args: <manifestPath> <--check|--apply>
        Path manifest = Path.of(args[0]);
        boolean checkOnly = args[1].equals("--check");
        int totalPending = 0;
        int totalAlready = 0;
        for (String line : Files.readAllLines(manifest)) {
            if (line.isBlank()) continue;
            String[] p = line.split("\\t");
            String kind = p[0];
            String label = p[1];
            Path inPath = Path.of(p[2]);
            Path outPath = Path.of(p[3]);
            Set<String> methods = new HashSet<>(Arrays.asList(p[4].split(",")));
            int expected = Integer.parseInt(p[5]);
            int[] res;
            if (kind.equals("NNL_CLEAR")) {
                res = patchNnlClear(inPath, outPath, checkOnly, methods, expected, label);
            } else if (kind.equals("HOLDER_EQ") || kind.equals("HOLDER_NE")) {
                String owner = p[6];
                Set<String> fields = new HashSet<>(Arrays.asList(p[7].split(",")));
                String desc = p[8];
                res = patchHolderCmp(inPath, outPath, checkOnly, methods, owner, fields, desc, kind.equals("HOLDER_NE"), expected, label);
            } else if (kind.equals("NAT_ANIM")) {
                res = patchNatAnim(inPath, outPath, checkOnly, label);
            } else if (kind.equals("NAT_FIREFLY")) {
                Path helperPath = Path.of(p[6]);
                res = patchNatFirefly(inPath, outPath, helperPath, checkOnly, label);
            } else {
                throw new IllegalArgumentException("Unknown kind: " + kind);
            }
            totalPending += res[0];
            totalAlready += res[1];
            if (res[0] > 0) {
                System.out.println("  " + label + ": " + (checkOnly ? "PENDING" : "PATCHED") + " (" + res[0] + "/" + expected + ")");
            } else {
                System.out.println("  " + label + ": ALREADY_PATCHED (" + res[1] + "/" + expected + ")");
            }
        }
        System.out.println("TOTAL pending=" + totalPending + " already=" + totalAlready);
        if (checkOnly && totalPending > 0) {
            System.exit(1);
        }
    }
}
"""


def build_jobs() -> dict[str, list[dict]]:
    jobs: dict[str, list[dict]] = {AC_JAR: [], AM_JAR: [], CAT_JAR: [], MM_JAR: [], NAT_JAR: []}
    for cls, methods, expected in AC_CLEAR_TARGETS:
        jobs[AC_JAR].append({"kind": "NNL_CLEAR", "cls": cls, "methods": methods, "expected": expected})
    for cls, f_owner, f_name in AC_HOLDER_EQ_TARGETS:
        jobs[AC_JAR].append({
            "kind": "HOLDER_EQ",
            "cls": cls,
            "methods": ["canBeAffected(Lnet/minecraft/world/effect/MobEffectInstance;)Z"],
            "expected": 1,
            "owner": f_owner,
            "fields": [f_name],
            "desc": "Lnet/minecraft/core/Holder;",
        })
    for cls, methods, expected in AM_CLEAR_TARGETS:
        jobs[AM_JAR].append({"kind": "NNL_CLEAR", "cls": cls, "methods": methods, "expected": expected})
    for cls, f_owner, f_name in AM_HOLDER_NE_TARGETS:
        jobs[AM_JAR].append({
            "kind": "HOLDER_NE",
            "cls": cls,
            "methods": ["canBeAffected(Lnet/minecraft/world/effect/MobEffectInstance;)Z"],
            "expected": 1,
            "owner": f_owner,
            "fields": [f_name],
            "desc": "Lnet/minecraft/core/Holder;",
        })
    for cls, methods, expected in CAT_CLEAR_TARGETS:
        jobs[CAT_JAR].append({"kind": "NNL_CLEAR", "cls": cls, "methods": methods, "expected": expected})
    jobs[MM_JAR].append({
        "kind": "HOLDER_NE",
        "cls": MM_SERVER_HANDLER,
        "methods": [
            "onAddPotionEffect(Lnet/neoforged/neoforge/event/entity/living/MobEffectEvent$Added;)V",
            "onRemovePotionEffect(Lnet/neoforged/neoforge/event/entity/living/MobEffectEvent$Remove;)V",
            "onPotionEffectExpire(Lnet/neoforged/neoforge/event/entity/living/MobEffectEvent$Expired;)V",
        ],
        "expected": 6,
        "owner": "com/bobmowzie/mowziesmobs/server/potion/EffectHandler",
        "fields": ["SUNBLOCK", "FROZEN"],
        "desc": "Lnet/neoforged/neoforge/registries/DeferredHolder;",
    })
    jobs[NAT_JAR].append({
        "kind": "NAT_ANIM",
        "cls": NAT_ANIM_CLS,
        "methods": ["-"],
        "expected": 3,
    })
    jobs[NAT_JAR].append({
        "kind": "NAT_FIREFLY",
        "cls": NAT_FIREFLY_CLS,
        "methods": ["-"],
        "expected": 3,
        "helper_cls": NAT_SODIUM_CLS,
    })
    return jobs


def apply_jar_updates(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_name(jar_path.name + ".w6tmp")
    if tmp_jar.exists():
        tmp_jar.unlink()
    try:
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for zi in zin.infolist():
                if zi.filename.startswith("META-INF/") and zi.filename.upper().endswith((".SF", ".RSA", ".DSA", ".EC")):
                    continue
                seen.add(zi.filename)
                data = updates.get(zi.filename)
                if data is None:
                    data = zin.read(zi.filename)
                write_zip_entry(zout, zi, data)
            for name in sorted(updates):
                if name not in seen:
                    new_zi = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
                    new_zi.compress_type = zipfile.ZIP_DEFLATED
                    write_zip_entry(zout, new_zi, updates[name])
        verify_zip_integrity(tmp_jar)
        atomic_replace(tmp_jar, jar_path)
    finally:
        if tmp_jar.exists():
            tmp_jar.unlink()


def run_patcher(mods_dir: Path, check_only: bool) -> int:
    jobs = build_jobs()
    sep = ";" if sys.platform == "win32" else ":"
    asm_cp = sep.join(find_asm_paths())
    javac = find_java_tool("javac")
    java = find_java_tool("java")

    missing = [j for j in jobs if not (mods_dir / j).is_file()]
    if missing:
        print(f"Missing target jar(s) in {mods_dir}: {missing}", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="w6_mobs_") as td:
        tmp = Path(td)
        src = tmp / "PatchW6MobsBosses.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        comp = subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
        if comp.returncode != 0:
            print(f"javac failed:\n{comp.stdout}\n{comp.stderr}", file=sys.stderr)
            return 2

        manifest_lines: list[str] = []
        outputs: list[tuple[str, str, Path]] = []
        idx = 0
        for jar_name, jar_jobs in jobs.items():
            jar_path = mods_dir / jar_name
            with zipfile.ZipFile(jar_path, "r") as z:
                names = set(z.namelist())
                for job in jar_jobs:
                    cls = job["cls"]
                    in_file = tmp / f"in_{idx}.class"
                    out_file = tmp / f"out_{idx}.class"
                    in_file.write_bytes(z.read(cls))
                    label = f"{jar_name}!{cls.removesuffix('.class')}"
                    fields = [job["kind"], label, str(in_file), str(out_file), ",".join(job["methods"]), str(job["expected"])]
                    if job["kind"] in ("HOLDER_EQ", "HOLDER_NE"):
                        fields.extend([job["owner"], ",".join(job["fields"]), job["desc"]])
                    elif job["kind"] == "NAT_FIREFLY":
                        helper_cls = job["helper_cls"]
                        helper_file = tmp / f"helper_{idx}.class"
                        if helper_cls in names:
                            helper_file.write_bytes(z.read(helper_cls))
                        fields.append(str(helper_file))
                        outputs.append((jar_name, helper_cls, helper_file))
                    manifest_lines.append("\t".join(fields))
                    outputs.append((jar_name, cls, out_file))
                    idx += 1

        manifest = tmp / "manifest.tsv"
        manifest.write_text("\n".join(manifest_lines) + "\n", encoding="utf-8")
        mode = "--check" if check_only else "--apply"
        run = subprocess.run([java, "-cp", f"{tmp}{sep}{asm_cp}", "PatchW6MobsBosses", str(manifest), mode], capture_output=True, text=True)
        if run.stdout:
            print(run.stdout, end="")
        if run.stderr:
            print(run.stderr, end="", file=sys.stderr)
        if check_only:
            return run.returncode
        if run.returncode != 0:
            return run.returncode

        by_jar: dict[str, dict[str, bytes]] = {}
        for jar_name, cls, out_file in outputs:
            if out_file.exists():
                by_jar.setdefault(jar_name, {})[cls] = out_file.read_bytes()
        for jar_name, updates in by_jar.items():
            jar_path = mods_dir / jar_name
            apply_jar_updates(jar_path, updates)
            verify_zip_integrity(jar_path)
            print(f"WROTE {jar_name}: {len(updates)} class(es), sha256={sha256_file(jar_path)}")
        return 0


def self_test(mods_dir: Path) -> int:
    jobs = build_jobs()
    with tempfile.TemporaryDirectory(prefix="w6_mobs_st_") as td:
        d1 = Path(td) / "run1"
        d2 = Path(td) / "run2"
        d1.mkdir()
        d2.mkdir()
        for jar_name in jobs:
            shutil.copy2(mods_dir / jar_name, d1 / jar_name)
            shutil.copy2(mods_dir / jar_name, d2 / jar_name)
        rc_pre = run_patcher(d1, check_only=True)
        rc1 = run_patcher(d1, check_only=False)
        if rc1 != 0:
            return rc1
        hashes1 = {j: sha256_file(d1 / j) for j in jobs}
        rc_post = run_patcher(d1, check_only=True)
        rc2 = run_patcher(d1, check_only=False)
        hashes1_idem = {j: sha256_file(d1 / j) for j in jobs}
        rc3 = run_patcher(d2, check_only=False)
        hashes2 = {j: sha256_file(d2 / j) for j in jobs}
        ok = (rc_pre == 1 and rc_post == 0 and rc2 == 0 and rc3 == 0 and hashes1 == hashes1_idem and hashes1 == hashes2)
        print(f"SELF_TEST pre_rc={rc_pre} post_rc={rc_post} IDEM={hashes1 == hashes1_idem} DET={hashes1 == hashes2} OK={ok}")
        for j in jobs:
            print(f"  {j}: {hashes1[j]}")
        return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("mods_dir", type=Path, help="Directory containing the target mod JARs")
    args = ap.parse_args()
    if args.check:
        return run_patcher(args.mods_dir, check_only=True)
    if args.apply:
        return run_patcher(args.mods_dir, check_only=False)
    return self_test(args.mods_dir)


if __name__ == "__main__":
    raise SystemExit(main())
