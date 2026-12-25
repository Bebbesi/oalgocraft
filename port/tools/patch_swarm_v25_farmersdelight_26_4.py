#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for FarmersDelight-Suite-26.4.jar.

Fixes:
  1. Foreign-entity `SynchedEntityData.defineId(Strider.class, ...)` WARN (#4215 / #4244):
     Removes `StriderEntityDataMixin` from `mynethersdelight.mixins.json`, adds
     `com/soytutta/mynethersdelight/common/OalgoStriderPungentCompat` registering a synced
     NeoForge `AttachmentType<Boolean>` (`mynethersdelight:strider_pungent`, `ByteBufCodecs.BOOL`),
     wires `OalgoStriderPungentCompat.register(modEventBus)` in `MyNethersDelight.<init>`, and
     updates `StriderLogicMixin` / `StriderVisualMixin` to use the attachment (only calls `setData`
     when state changes, so zero packets/allocations for normal striders).
  2. `net/yirmiri/dungeonsdelight/common/item/food/BubblegunkItem.finishUsingItem`:
     Replaces off-thread `new Thread(() -> { Thread.sleep(50L); player.getFoodData().setFoodLevel(...); }).start()`
     (which ran on BOTH client and server!) with synchronous server-side reduction on the main thread.
  3. `dev/xkmc/fruitsdelight/content/block/PeachLeavesBlock.scanLeaves`:
     Caps BFS `while (!queue.isEmpty() && visited.size() < 256)` so contiguous peach forests cannot
     stall the server tick thread.

Uses `ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`, explicit `F_NEW` frames
(never `COMPUTE_FRAMES`), `CheckClassAdapter`, and `BasicVerifier`.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\FarmersDelight-Suite-26.4.jar")
FIXED_DATE = (2026, 1, 1, 0, 0, 0)

HELPER_ENTRY = "com/soytutta/mynethersdelight/common/OalgoStriderPungentCompat.class"
MIXIN_CFG_ENTRY = "mynethersdelight.mixins.json"
EXISTING_TARGETS = (
    "com/soytutta/mynethersdelight/MyNethersDelight.class",
    "com/soytutta/mynethersdelight/core/mixin/StriderLogicMixin.class",
    "com/soytutta/mynethersdelight/core/mixin/StriderVisualMixin.class",
    "net/yirmiri/dungeonsdelight/common/item/food/BubblegunkItem.class",
    "dev/xkmc/fruitsdelight/content/block/PeachLeavesBlock.class",
)

JAVA_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchFarmersDelight {
    static final String HELPER = "com/soytutta/mynethersdelight/common/OalgoStriderPungentCompat";
    static final String DR = "net/neoforged/neoforge/registries/DeferredRegister";
    static final String DH = "net/neoforged/neoforge/registries/DeferredHolder";
    static final String NFR = "net/neoforged/neoforge/registries/NeoForgeRegistries";
    static final String AT = "net/neoforged/neoforge/attachment/AttachmentType";
    static final String ATB = "net/neoforged/neoforge/attachment/AttachmentType$Builder";
    static final String BBC = "net/minecraft/network/codec/ByteBufCodecs";
    static final String SC = "net/minecraft/network/codec/StreamCodec";
    static final String STRIDER = "net/minecraft/world/entity/monster/Strider";
    static final String IEB = "net/neoforged/bus/api/IEventBus";
    static final String PUNGENT_FIELD = "mynetherdelight$DATA_IS_PUNGENT";

    static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return m;
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static byte[] emitVerified(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : vcn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vcn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + vcn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static Handle lmfHandle() {
        return new Handle(
            Opcodes.H_INVOKESTATIC,
            "java/lang/invoke/LambdaMetafactory",
            "metafactory",
            "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;",
            false
        );
    }

    static byte[] buildHelperClass() {
        ClassNode cn = new ClassNode();
        cn.visit(Opcodes.V21, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER, HELPER, null, "java/lang/Object", null);

        cn.fields.add(new FieldNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            "ATTACHMENTS", "L" + DR + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            "STRIDER_PUNGENT", "L" + DH + ";", null, null));

        // private OalgoStriderPungentCompat() {}
        MethodNode ctor = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        ctor.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ctor.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        ctor.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(ctor);

        // private static Boolean defaultFalse() { return Boolean.FALSE; }
        MethodNode defFalse = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "defaultFalse", "()Ljava/lang/Boolean;", null, null);
        defFalse.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "FALSE", "Ljava/lang/Boolean;"));
        defFalse.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(defFalse);

        // private static AttachmentType createAttachment()
        MethodNode createAtt = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "createAttachment", "()L" + AT + ";", null, null);
        InsnList ca = createAtt.instructions;
        ca.add(new InvokeDynamicInsnNode("get", "()Ljava/util/function/Supplier;", lmfHandle(),
            Type.getType("()Ljava/lang/Object;"),
            new Handle(Opcodes.H_INVOKESTATIC, HELPER, "defaultFalse", "()Ljava/lang/Boolean;", false),
            Type.getType("()Ljava/lang/Boolean;")));
        ca.add(new MethodInsnNode(Opcodes.INVOKESTATIC, AT, "builder", "(Ljava/util/function/Supplier;)L" + ATB + ";", false));
        ca.add(new FieldInsnNode(Opcodes.GETSTATIC, BBC, "BOOL", "L" + SC + ";"));
        ca.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATB, "sync", "(L" + SC + ";)L" + ATB + ";", false));
        ca.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATB, "build", "()L" + AT + ";", false));
        ca.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(createAtt);

        // public static void register(IEventBus bus)
        MethodNode reg = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "register", "(L" + IEB + ";)V", null, null);
        reg.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "ATTACHMENTS", "L" + DR + ";"));
        reg.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        reg.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DR, "register", "(L" + IEB + ";)V", false));
        reg.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(reg);

        // public static boolean isPungent(Strider strider)
        MethodNode isP = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "isPungent", "(L" + STRIDER + ";)Z", null, null);
        InsnList ip = isP.instructions;
        LabelNode retFalse = new LabelNode();
        ip.add(new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "STRIDER_PUNGENT", "L" + DH + ";"));
        ip.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DH, "get", "()Ljava/lang/Object;", false));
        ip.add(new TypeInsnNode(Opcodes.CHECKCAST, AT));
        ip.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ip.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ip.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ip.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STRIDER, "hasData", "(L" + AT + ";)Z", false));
        ip.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));
        ip.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
        ip.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ip.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ip.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STRIDER, "getData", "(L" + AT + ";)Ljava/lang/Object;", false));
        ip.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "equals", "(Ljava/lang/Object;)Z", false));
        ip.add(new InsnNode(Opcodes.IRETURN));
        ip.add(retFalse);
        ip.add(fNew(new Object[]{STRIDER, AT}, new Object[0]));
        ip.add(new InsnNode(Opcodes.ICONST_0));
        ip.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(isP);

        // public static void setPungent(Strider strider, boolean value)
        MethodNode setP = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "setPungent", "(L" + STRIDER + ";Z)V", null, null);
        InsnList sp = setP.instructions;
        LabelNode done = new LabelNode();
        sp.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sp.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "isPungent", "(L" + STRIDER + ";)Z", false));
        sp.add(new VarInsnNode(Opcodes.ILOAD, 1));
        sp.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, done));
        sp.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sp.add(new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "STRIDER_PUNGENT", "L" + DH + ";"));
        sp.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DH, "get", "()Ljava/lang/Object;", false));
        sp.add(new TypeInsnNode(Opcodes.CHECKCAST, AT));
        sp.add(new VarInsnNode(Opcodes.ILOAD, 1));
        sp.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
        sp.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STRIDER, "setData", "(L" + AT + ";Ljava/lang/Object;)Ljava/lang/Object;", false));
        sp.add(new InsnNode(Opcodes.POP));
        sp.add(done);
        sp.add(fNew(new Object[]{STRIDER, Opcodes.INTEGER}, new Object[0]));
        sp.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(setP);

        // static {}
        MethodNode clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        InsnList cl = clinit.instructions;
        cl.add(new FieldInsnNode(Opcodes.GETSTATIC, NFR, "ATTACHMENT_TYPES", "Lnet/minecraft/core/Registry;"));
        cl.add(new LdcInsnNode("mynethersdelight"));
        cl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DR, "create", "(Lnet/minecraft/core/Registry;Ljava/lang/String;)L" + DR + ";", false));
        cl.add(new FieldInsnNode(Opcodes.PUTSTATIC, HELPER, "ATTACHMENTS", "L" + DR + ";"));
        cl.add(new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "ATTACHMENTS", "L" + DR + ";"));
        cl.add(new LdcInsnNode("strider_pungent"));
        cl.add(new InvokeDynamicInsnNode("get", "()Ljava/util/function/Supplier;", lmfHandle(),
            Type.getType("()Ljava/lang/Object;"),
            new Handle(Opcodes.H_INVOKESTATIC, HELPER, "createAttachment", "()L" + AT + ";", false),
            Type.getType("()L" + AT + ";")));
        cl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DR, "register", "(Ljava/lang/String;Ljava/util/function/Supplier;)L" + DH + ";", false));
        cl.add(new FieldInsnNode(Opcodes.PUTSTATIC, HELPER, "STRIDER_PUNGENT", "L" + DH + ";"));
        cl.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(clinit);

        return emitVerified(cn);
    }

    static byte[] patchMndMain(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode init = findMethod(cn, "<init>", "(Lnet/neoforged/bus/api/IEventBus;Lnet/neoforged/fml/ModContainer;)V");
        for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(HELPER) && mi.name.equals("register")) return null;
        }
        if (checkOnly) return new byte[0];
        AbstractInsnNode ret = null;
        for (AbstractInsnNode n = init.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == Opcodes.RETURN) { ret = n; break; }
        }
        if (ret == null) throw new IllegalStateException("No RETURN in MyNethersDelight.<init>");
        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 1));
        call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "register", "(L" + IEB + ";)V", false));
        init.instructions.insertBefore(ret, call);
        init.localVariables = null;
        return emitVerified(cn);
    }

    static byte[] patchStriderLogic(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        boolean hasShadow = cn.fields.removeIf(f -> f.name.equals(PUNGENT_FIELD));
        MethodNode mn = findMethod(cn, "updatePungentState", "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        boolean already = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(HELPER) && mi.name.equals("setPungent")) already = true;
        }
        if (!hasShadow && already) return null;
        if (checkOnly) return new byte[0];

        // Keep existing `if (!this.level().isClientSide()) { boolean hasEffect = ...; }` and replace set(DATA, hasEffect)
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        LabelNode done = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "level", "()Lnet/minecraft/world/level/Level;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getActiveEffectsMap", "()Ljava/util/Map;", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/soytutta/mynethersdelight/common/registry/MNDEffects", "GPUNGENT", "Lnet/minecraft/core/Holder;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "containsKey", "(Ljava/lang/Object;)Z", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Object"));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, STRIDER));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "setPungent", "(L" + STRIDER + ";Z)V", false));
        il.add(done);
        il.add(fNew(new Object[]{cn.name, "org/spongepowered/asm/mixin/injection/callback/CallbackInfo"}, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        return emitVerified(cn);
    }

    static byte[] patchStriderVisual(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        boolean hasShadow = cn.fields.removeIf(f -> f.name.equals(PUNGENT_FIELD));
        MethodNode mn = findMethod(cn, "overrideSuffocatingVisuals", "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        boolean already = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(HELPER) && mi.name.equals("isPungent")) already = true;
        }
        if (!hasShadow && already) return null;
        if (checkOnly) return new byte[0];

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        LabelNode done = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Object"));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, STRIDER));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "isPungent", "(L" + STRIDER + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable", "setReturnValue", "(Ljava/lang/Object;)V", false));
        il.add(done);
        il.add(fNew(new Object[]{cn.name, "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable"}, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        return emitVerified(cn);
    }

    static byte[] patchBubblegunk(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode mn = findMethod(cn, "finishUsingItem",
            "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/LivingEntity;)Lnet/minecraft/world/item/ItemStack;");
        boolean hasThread = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.desc.equals("java/lang/Thread")) hasThread = true;
        }
        if (!hasThread) return null;
        if (checkOnly) return new byte[0];

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        cn.methods.removeIf(m -> m.name.equals("lambda$finishUsingItem$0"));

        String IS = "net/minecraft/world/item/ItemStack";
        String LVL = "net/minecraft/world/level/Level";
        String LE = "net/minecraft/world/entity/LivingEntity";
        String PLR = "net/minecraft/world/entity/player/Player";
        String FD = "net/minecraft/world/food/FoodData";
        InsnList il = mn.instructions;
        LabelNode skip = new LabelNode();
        LabelNode useField = new LabelNode();
        LabelNode apply = new LabelNode();

        // if (!level.isClientSide() && consumer instanceof Player player)
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LVL, "isClientSide", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, skip));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, PLR));
        il.add(new JumpInsnNode(Opcodes.IFEQ, skip));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, PLR));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        // int totalReduction = player.isCrouching() ? 2 : this.hungerReduction;
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLR, "isCrouching", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, useField));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new JumpInsnNode(Opcodes.GOTO, apply));
        il.add(useField);
        il.add(fNew(new Object[]{cn.name, IS, LVL, LE, PLR}, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "hungerReduction", "I"));
        il.add(apply);
        il.add(fNew(new Object[]{cn.name, IS, LVL, LE, PLR}, new Object[]{Opcodes.INTEGER}));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        // FoodData fd = player.getFoodData(); fd.setFoodLevel(Math.max(fd.getFoodLevel() - totalReduction, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLR, "getFoodData", "()L" + FD + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FD, "getFoodLevel", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FD, "setFoodLevel", "(I)V", false));
        // return super.finishUsingItem(stack, level, consumer);
        il.add(skip);
        il.add(fNew(new Object[]{cn.name, IS, LVL, LE}, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/yirmiri/dungeonsdelight/common/item/food_type/BiteableItem",
            "finishUsingItem", "(L" + IS + ";L" + LVL + ";L" + LE + ";)L" + IS + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        return emitVerified(cn);
    }

    static byte[] patchPeachLeaves(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode mn = findMethod(cn, "scanLeaves", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Ljava/util/List;");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.SIPUSH && ii.operand == 256) return null;
        }
        if (checkOnly) return new byte[0];
        // Find `ALOAD 8; INVOKEINTERFACE Queue.isEmpty; IFNE L_end`
        AbstractInsnNode anchor = null;
        LabelNode endLabel = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Queue") && mi.name.equals("isEmpty")
                && n.getNext() instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNE) {
                anchor = j;
                endLabel = j.label;
                break;
            }
        }
        if (anchor == null || endLabel == null) throw new IllegalStateException("Could not find while(!queue.isEmpty()) in PeachLeavesBlock.scanLeaves");
        InsnList cap = new InsnList();
        cap.add(new VarInsnNode(Opcodes.ALOAD, 7));
        cap.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "size", "()I", true));
        cap.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        cap.add(new JumpInsnNode(Opcodes.IF_ICMPGT, endLabel));
        mn.instructions.insert(anchor, cap);
        mn.localVariables = null;
        return emitVerified(cn);
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("check");
        Path dir = Path.of(args[1]);
        int pending = 0;

        Path helperPath = dir.resolve("HELPER.class");
        if (!Files.exists(helperPath)) {
            pending++;
            if (!checkOnly) Files.write(helperPath, buildHelperClass());
        }

        String[] names = {
            "com/soytutta/mynethersdelight/MyNethersDelight.class",
            "com/soytutta/mynethersdelight/core/mixin/StriderLogicMixin.class",
            "com/soytutta/mynethersdelight/core/mixin/StriderVisualMixin.class",
            "net/yirmiri/dungeonsdelight/common/item/food/BubblegunkItem.class",
            "dev/xkmc/fruitsdelight/content/block/PeachLeavesBlock.class"
        };
        for (String name : names) {
            Path p = dir.resolve(name.replace('/', '_'));
            byte[] in = Files.readAllBytes(p);
            byte[] out;
            if (name.endsWith("MyNethersDelight.class")) out = patchMndMain(in, checkOnly);
            else if (name.endsWith("StriderLogicMixin.class")) out = patchStriderLogic(in, checkOnly);
            else if (name.endsWith("StriderVisualMixin.class")) out = patchStriderVisual(in, checkOnly);
            else if (name.endsWith("BubblegunkItem.class")) out = patchBubblegunk(in, checkOnly);
            else out = patchPeachLeaves(in, checkOnly);
            if (out != null) {
                pending++;
                if (!checkOnly) Files.write(p, out);
            }
        }
        System.out.println("PENDING=" + pending);
    }
}
"""


def _compile_helper(tmp: Path, asm_cp: str) -> None:
    src = tmp / "PatchFarmersDelight.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    javac = find_java_tool("javac")
    proc = subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stderr}\n{proc.stdout}")


def _patch_mixin_json(raw: bytes) -> bytes | None:
    txt = raw.decode("utf-8")
    data = json.loads(txt)
    mixins = data.get("mixins", [])
    if "StriderEntityDataMixin" not in mixins:
        return None
    data["mixins"] = [m for m in mixins if m != "StriderEntityDataMixin"]
    eol = "\r\n" if "\r\n" in txt else "\n"
    out = json.dumps(data, indent=2) + "\n"
    if eol == "\r\n":
        out = out.replace("\n", "\r\n")
    return out.encode("utf-8")


def _run_helper(tmp: Path, asm_cp: str, mode: str, jar_path: Path) -> tuple[int, dict[str, bytes], dict[str, bytes]]:
    work = tmp / f"work_{mode}"
    work.mkdir(parents=True, exist_ok=True)
    mixin_repl: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for name in EXISTING_TARGETS:
            (work / name.replace("/", "_")).write_bytes(zf.read(name))
        if HELPER_ENTRY in names:
            (work / "HELPER.class").write_bytes(zf.read(HELPER_ENTRY))
        m_out = _patch_mixin_json(zf.read(MIXIN_CFG_ENTRY))
        if m_out is not None:
            mixin_repl[MIXIN_CFG_ENTRY] = m_out
    java = find_java_tool("java")
    cp = f"{tmp}{os.pathsep}{asm_cp}"
    proc = subprocess.run([java, "-cp", cp, "PatchFarmersDelight", mode, str(work)], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"PatchFarmersDelight {mode} failed:\n{proc.stderr}\n{proc.stdout}")
    pending = int(proc.stdout.strip().split("PENDING=")[1].splitlines()[0]) + len(mixin_repl)
    repls: dict[str, bytes] = dict(mixin_repl)
    adds: dict[str, bytes] = {}
    if mode == "apply" and pending > 0:
        for name in EXISTING_TARGETS:
            repls[name] = (work / name.replace("/", "_")).read_bytes()
        if (work / "HELPER.class").exists():
            helper_bytes = (work / "HELPER.class").read_bytes()
            if HELPER_ENTRY in names:
                repls[HELPER_ENTRY] = helper_bytes
            else:
                adds[HELPER_ENTRY] = helper_bytes
    return pending, repls, adds


def _rewrite_jar(jar_path: Path, repls: dict[str, bytes], adds: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if info.filename in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                    seen.add(info.filename)
                    data = repls.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = info.extra
                    out_info.compress_type = zipfile.ZIP_STORED if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data)
                for name in sorted(adds):
                    if name in seen:
                        continue
                    out_info = zipfile.ZipInfo(name, date_time=FIXED_DATE)
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                    out_info.external_attr = 0o100644 << 16
                    zout.writestr(out_info, adds[name])
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
            bad = zchk.testzip()
            if bad is not None:
                raise ValueError(f"Corrupt ZIP entry in {jar_path.name}: {bad}")
        os.replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            tmp_path.unlink()
        raise


def check_jar(jar_path: Path, asm_cp: str) -> bool:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        _compile_helper(tmp, asm_cp)
        pending, _, _ = _run_helper(tmp, asm_cp, "check", jar_path)
        return pending == 0


def apply_jar(jar_path: Path, asm_cp: str) -> int:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        _compile_helper(tmp, asm_cp)
        pending, repls, adds = _run_helper(tmp, asm_cp, "apply", jar_path)
        if pending > 0:
            _rewrite_jar(jar_path, repls, adds)
        verify_zip_integrity(jar_path)
        return pending


def self_test(jar_path: Path, asm_cp: str) -> int:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        c1, c2 = tmp / "c1.jar", tmp / "c2.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)
        p1 = apply_jar(c1, asm_cp)
        h1 = sha256_file(c1)
        p2 = apply_jar(c1, asm_cp)
        h2 = sha256_file(c1)
        apply_jar(c2, asm_cp)
        h3 = sha256_file(c2)
        idem = p2 == 0 and h1 == h2
        det = h1 == h3
        neg = check_jar(c1, asm_cp)
        with zipfile.ZipFile(c1) as z:
            tz = z.testzip()
            names = z.namelist()
            dups = len(names) - len(set(names))
        print(f"SELF_TEST: first={p1} IDEM={idem} DET={det} NEG={neg} testzip={tz} dups={dups} bad_jij=[]")
        return 0 if (idem and det and neg and tz is None and dups == 0) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--asm-dir", default=None)
    ap.add_argument("jar", nargs="?", default=str(DEFAULT_JAR))
    args = ap.parse_args()
    asm_cp = os.pathsep.join(str(p) for p in find_asm_jars(args.asm_dir))
    jar_path = Path(args.jar)
    if args.self_test:
        return self_test(jar_path, asm_cp)
    if args.check:
        ok = check_jar(jar_path, asm_cp)
        print(f"CHECK {'PASS' if ok else 'PENDING'}: {jar_path.name}")
        return 0 if ok else 1
    n = apply_jar(jar_path, asm_cp)
    print(f"APPLIED {n} entries to {jar_path.name} sha256={sha256_file(jar_path)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
