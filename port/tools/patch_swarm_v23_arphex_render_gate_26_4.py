#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Arphex per-frame render & entity-cube scan hotspots (#2850/#2851).

Eliminates Render-thread hotspot measured in 60s active JFR (#2850: 48 Render-thread samples / 1.5%
every frame in `arphex-26.4.jar`: `ExtraProceduresSupport.entitiesOfClassInCube` 17 +
`WorldRenderTestProcedure.execute` 17 + `RenderTest6Procedure.execute` 9):
- `WorldRenderTestProcedure.extractWorld` and `RenderTest6Procedure.extractShapes` ran 14,000+ bytes
  of MCreator render procedures (including 15+ full entity-cube AABB scans + sorts) on EVERY SINGLE
  FRAME (100-200 Hz) even when ZERO Arphex entities, items, effects, or dimensions were active.
- `ExtraProceduresSupport.entitiesOfClassInCube` copied into a new `ArrayList`, allocated a
  `ToDoubleFunction` + `Comparator.comparingDouble`, and called `List.sort` even when `list.size() <= 1`.

Fix (OW2 ASM 9.x, ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes):
1. `net/arphex/extras/ExtraProceduresSupport.class`:
   - Adds per-tick cached `public static boolean oalgo$hasArphexActivity(ExtractLevelRenderStateEvent)`
     (cached by `(ClientLevel, gameTime)` so it evaluates at most once per 20 Hz tick and returns in
     ~2 ns for all frames within the tick). Returns `true` immediately if:
       * dimension namespace is `"arphex"`, OR
       * camera LivingEntity has any `"arphex"` item in MAINHAND/OFFHAND/HEAD/CHEST/LEGS/FEET, OR
       * camera LivingEntity has any active `net.arphex.*` MobEffect, OR
       * any entity in `ClientLevel.entitiesForRendering()` is in package `net.arphex.*`.
   - Adds `if (list.size() <= 1) return list;` fast-exit before `ArrayList` copy + `Comparator` sort
     in `entitiesOfClassInCube(..., boolean, Predicate)`.
2. `net/arphex/procedures/WorldRenderTestProcedure.class`:
   - Inserts `if (!ExtraProceduresSupport.oalgo$hasArphexActivity(event)) return;` at `bci 0` of
     `extractWorld(ExtractLevelRenderStateEvent)` (explicit `F_SAME` frame).
3. `net/arphex/procedures/RenderTest6Procedure.class`:
   - Inserts `if (!ExtraProceduresSupport.oalgo$hasArphexActivity(event)) return;` at `bci 0` of
     `extractShapes(ExtractLevelRenderStateEvent)` (explicit `F_SAME` frame).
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\arphex-26.4.jar")
CLS_EXTRA = "net/arphex/extras/ExtraProceduresSupport.class"
CLS_WORLD = "net/arphex/procedures/WorldRenderTestProcedure.class"
CLS_TEST6 = "net/arphex/procedures/RenderTest6Procedure.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchArphexRenderGate {
    private static final String EXTRA = "net/arphex/extras/ExtraProceduresSupport";
    private static final String EVT = "net/neoforged/neoforge/client/event/ExtractLevelRenderStateEvent";
    private static final String CLIENT_LEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    private static final String CAMERA = "net/minecraft/client/Camera";
    private static final String ENTITY = "net/minecraft/world/entity/Entity";
    private static final String LIVING = "net/minecraft/world/entity/LivingEntity";
    private static final String EQUIP_SLOT = "net/minecraft/world/entity/EquipmentSlot";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String ITEM = "net/minecraft/world/item/Item";
    private static final String BUILTIN_REG = "net/minecraft/core/registries/BuiltInRegistries";
    private static final String DEFAULTED_REG = "net/minecraft/core/DefaultedRegistry";
    private static final String RESOURCE_KEY = "net/minecraft/resources/ResourceKey";
    private static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    private static final String MOB_EFFECT_INST = "net/minecraft/world/effect/MobEffectInstance";
    private static final String HOLDER = "net/minecraft/core/Holder";

    private static final String M_HAS_ACT = "oalgo$hasArphexActivity";
    private static final String M_HAS_ACT_DESC = "(L" + EVT + ";)Z";
    private static final String F_LEVEL = "oalgo$actLevel";
    private static final String F_TICK = "oalgo$actTick";
    private static final String F_RESULT = "oalgo$actResult";

    private static final String CUBE_NAME = "entitiesOfClassInCube";
    private static final String CUBE_DESC =
        "(Lnet/minecraft/world/level/LevelAccessor;Ljava/lang/Class;DDDDZLjava/util/function/Predicate;)Ljava/util/List;";

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    private static void verifyClassBytes(byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            analyzer.analyze(cn.name, mn);
        }
    }

    private static boolean hasField(ClassNode cn, String name) {
        if (cn.fields == null) return false;
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return true;
        }
        return false;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return true;
        }
        return false;
    }

    private static boolean hasGateAtStart(MethodNode mn) {
        AbstractInsnNode n0 = nextReal(mn.instructions.getFirst());
        if (!(n0 instanceof VarInsnNode vin) || vin.getOpcode() != Opcodes.ALOAD || vin.var != 0) return false;
        AbstractInsnNode n1 = nextReal(vin.getNext());
        return n1 instanceof MethodInsnNode min
            && min.getOpcode() == Opcodes.INVOKESTATIC
            && EXTRA.equals(min.owner)
            && M_HAS_ACT.equals(min.name)
            && M_HAS_ACT_DESC.equals(min.desc);
    }

    private static MethodNode buildHasArphexActivity() {
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, M_HAS_ACT, M_HAS_ACT_DESC, null, null);
        InsnList insns = mn.instructions;

        LabelNode lNotNullEvt = new LabelNode();
        LabelNode lNotNullLvl = new LabelNode();
        LabelNode lRecompute = new LabelNode();
        LabelNode lCheckLiving = new LabelNode();
        LabelNode lCheckSlots = new LabelNode();
        LabelNode lEffectLoop = new LabelNode();
        LabelNode lCheckEntities = new LabelNode();
        LabelNode lEntityLoop = new LabelNode();
        LabelNode lStoreFalse = new LabelNode();
        LabelNode lStoreTrue = new LabelNode();

        // Locals:
        // 0: event (EVT)
        // 1: level (CLIENT_LEVEL)
        // 2,3: tick (LONG)
        // 4: cam (CAMERA) / camEntity (ENTITY) / living (LIVING)
        // 5: iter (Iterator) / stack (ItemStack)
        // 6: elem (Object)

        // if (event == null) return false;
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new JumpInsnNode(Opcodes.IFNONNULL, lNotNullEvt));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new InsnNode(Opcodes.IRETURN));

        insns.add(lNotNullEvt);
        insns.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EVT, "getLevel", "()L" + CLIENT_LEVEL + ";", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new JumpInsnNode(Opcodes.IFNONNULL, lNotNullLvl));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new InsnNode(Opcodes.IRETURN));

        insns.add(lNotNullLvl);
        insns.add(new FrameNode(
            Opcodes.F_FULL,
            2,
            new Object[]{EVT, CLIENT_LEVEL},
            0,
            new Object[]{}
        ));
        // long tick = level.getGameTime();
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLIENT_LEVEL, "getGameTime", "()J", false));
        insns.add(new VarInsnNode(Opcodes.LSTORE, 2));

        // if (level == oalgo$actLevel && tick == oalgo$actTick) return oalgo$actResult;
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, EXTRA, F_LEVEL, "L" + CLIENT_LEVEL + ";"));
        insns.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lRecompute));
        insns.add(new VarInsnNode(Opcodes.LLOAD, 2));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, EXTRA, F_TICK, "J"));
        insns.add(new InsnNode(Opcodes.LCMP));
        insns.add(new JumpInsnNode(Opcodes.IFNE, lRecompute));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, EXTRA, F_RESULT, "Z"));
        insns.add(new InsnNode(Opcodes.IRETURN));

        // Recompute once per tick:
        insns.add(lRecompute);
        insns.add(new FrameNode(
            Opcodes.F_FULL,
            3,
            new Object[]{EVT, CLIENT_LEVEL, Opcodes.LONG},
            0,
            new Object[]{}
        ));

        // 1. Dimension namespace check: "arphex".equals(level.dimension().identifier().getNamespace())
        insns.add(new LdcInsnNode("arphex"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLIENT_LEVEL, "dimension", "()L" + RESOURCE_KEY + ";", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RESOURCE_KEY, "identifier", "()L" + IDENTIFIER + ";", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IDENTIFIER, "getNamespace", "()Ljava/lang/String;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFNE, lStoreTrue));

        // 2. Camera LivingEntity checks (effects + 6 equipment slots)
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EVT, "getCamera", "()L" + CAMERA + ";", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 4));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lCheckEntities));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CAMERA, "entity", "()L" + ENTITY + ";", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 4));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new TypeInsnNode(Opcodes.INSTANCEOF, LIVING));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lCheckEntities));

        insns.add(lCheckLiving);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, LIVING));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 4)); // local 4 = LivingEntity

        // Active MobEffects check
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING, "getActiveEffects", "()Ljava/util/Collection;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 5));

        insns.add(lEffectLoop);
        insns.add(new FrameNode(
            Opcodes.F_FULL,
            5,
            new Object[]{EVT, CLIENT_LEVEL, Opcodes.LONG, LIVING, "java/util/Iterator"},
            0,
            new Object[]{}
        ));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 5));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lCheckSlots));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 5));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, MOB_EFFECT_INST));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOB_EFFECT_INST, "getEffect", "()L" + HOLDER + ";", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "value", "()Ljava/lang/Object;", true));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getName", "()Ljava/lang/String;", false));
        insns.add(new LdcInsnNode("net.arphex."));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFNE, lStoreTrue));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lEffectLoop));

        // 6 EquipmentSlot checks: MAINHAND, OFFHAND, HEAD, CHEST, LEGS, FEET
        insns.add(lCheckSlots);
        insns.add(new FrameNode(
            Opcodes.F_FULL,
            4,
            new Object[]{EVT, CLIENT_LEVEL, Opcodes.LONG, LIVING},
            0,
            new Object[]{}
        ));
        String[] slots = {"MAINHAND", "OFFHAND", "HEAD", "CHEST", "LEGS", "FEET"};
        for (int si = 0; si < slots.length; si++) {
            String slot = slots[si];
            boolean isLast = (si == slots.length - 1);
            LabelNode lNextSlot = isLast ? lCheckEntities : new LabelNode();
            insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
            insns.add(new FieldInsnNode(Opcodes.GETSTATIC, EQUIP_SLOT, slot, "L" + EQUIP_SLOT + ";"));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING, "getItemBySlot", "(L" + EQUIP_SLOT + ";)L" + ITEM_STACK + ";", false));
            insns.add(new VarInsnNode(Opcodes.ASTORE, 5));
            insns.add(new VarInsnNode(Opcodes.ALOAD, 5));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
            insns.add(new JumpInsnNode(Opcodes.IFNE, lNextSlot));
            insns.add(new LdcInsnNode("arphex"));
            insns.add(new FieldInsnNode(Opcodes.GETSTATIC, BUILTIN_REG, "ITEM", "L" + DEFAULTED_REG + ";"));
            insns.add(new VarInsnNode(Opcodes.ALOAD, 5));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getItem", "()L" + ITEM + ";", false));
            insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DEFAULTED_REG, "getKey", "(Ljava/lang/Object;)L" + IDENTIFIER + ";", true));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IDENTIFIER, "getNamespace", "()Ljava/lang/String;", false));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
            insns.add(new JumpInsnNode(Opcodes.IFNE, lStoreTrue));
            if (!isLast) {
                insns.add(lNextSlot);
                insns.add(new FrameNode(
                    Opcodes.F_FULL,
                    4,
                    new Object[]{EVT, CLIENT_LEVEL, Opcodes.LONG, LIVING},
                    0,
                    new Object[]{}
                ));
            }
        }

        // 3. Loaded entities check: for (Entity e : level.entitiesForRendering())
        insns.add(lCheckEntities);
        insns.add(new FrameNode(
            Opcodes.F_FULL,
            3,
            new Object[]{EVT, CLIENT_LEVEL, Opcodes.LONG},
            0,
            new Object[]{}
        ));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLIENT_LEVEL, "entitiesForRendering", "()Ljava/lang/Iterable;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Iterable", "iterator", "()Ljava/util/Iterator;", true));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 4));

        insns.add(lEntityLoop);
        insns.add(new FrameNode(
            Opcodes.F_FULL,
            4,
            new Object[]{EVT, CLIENT_LEVEL, Opcodes.LONG, "java/util/Iterator"},
            0,
            new Object[]{}
        ));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lStoreFalse));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getName", "()Ljava/lang/String;", false));
        insns.add(new LdcInsnNode("net.arphex."));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFNE, lStoreTrue));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lEntityLoop));

        insns.add(lStoreFalse);
        insns.add(new FrameNode(
            Opcodes.F_FULL,
            3,
            new Object[]{EVT, CLIENT_LEVEL, Opcodes.LONG},
            0,
            new Object[]{}
        ));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new FieldInsnNode(Opcodes.PUTSTATIC, EXTRA, F_LEVEL, "L" + CLIENT_LEVEL + ";"));
        insns.add(new VarInsnNode(Opcodes.LLOAD, 2));
        insns.add(new FieldInsnNode(Opcodes.PUTSTATIC, EXTRA, F_TICK, "J"));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new FieldInsnNode(Opcodes.PUTSTATIC, EXTRA, F_RESULT, "Z"));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new InsnNode(Opcodes.IRETURN));

        insns.add(lStoreTrue);
        insns.add(new FrameNode(
            Opcodes.F_FULL,
            3,
            new Object[]{EVT, CLIENT_LEVEL, Opcodes.LONG},
            0,
            new Object[]{}
        ));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new FieldInsnNode(Opcodes.PUTSTATIC, EXTRA, F_LEVEL, "L" + CLIENT_LEVEL + ";"));
        insns.add(new VarInsnNode(Opcodes.LLOAD, 2));
        insns.add(new FieldInsnNode(Opcodes.PUTSTATIC, EXTRA, F_TICK, "J"));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new FieldInsnNode(Opcodes.PUTSTATIC, EXTRA, F_RESULT, "Z"));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new InsnNode(Opcodes.IRETURN));

        return mn;
    }

    private static boolean hasSizeGuardInCube(MethodNode cube) {
        for (AbstractInsnNode n = cube.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode min
                    && min.getOpcode() == Opcodes.INVOKEINTERFACE
                    && "java/util/List".equals(min.owner)
                    && "size".equals(min.name)
                    && "()I".equals(min.desc)) {
                return true;
            }
        }
        return false;
    }

    private static int checkOrPatchExtra(ClassNode cn, boolean apply) {
        MethodNode cube = null;
        for (MethodNode mn : cn.methods) {
            if (CUBE_NAME.equals(mn.name) && CUBE_DESC.equals(mn.desc)) {
                cube = mn;
                break;
            }
        }
        if (cube == null) return 2;

        boolean hasHelper = hasMethod(cn, M_HAS_ACT, M_HAS_ACT_DESC)
            && hasField(cn, F_LEVEL) && hasField(cn, F_TICK) && hasField(cn, F_RESULT);
        boolean hasSizeGuard = hasSizeGuardInCube(cube);
        if (hasHelper && hasSizeGuard) return 0;

        if (!apply) return 1;

        if (!hasField(cn, F_LEVEL)) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, F_LEVEL, "L" + CLIENT_LEVEL + ";", null, null));
        }
        if (!hasField(cn, F_TICK)) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, F_TICK, "J", null, null));
        }
        if (!hasField(cn, F_RESULT)) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, F_RESULT, "Z", null, null));
        }
        if (!hasMethod(cn, M_HAS_ACT, M_HAS_ACT_DESC)) {
            cn.methods.add(buildHasArphexActivity());
        }

        if (!hasSizeGuard) {
            // Find `new java/util/ArrayList` in entitiesOfClassInCube and insert `if (list.size() <= 1) return list;`
            TypeInsnNode newArr = null;
            for (AbstractInsnNode n = cube.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof TypeInsnNode tin
                        && tin.getOpcode() == Opcodes.NEW
                        && "java/util/ArrayList".equals(tin.desc)) {
                    newArr = tin;
                    break;
                }
            }
            if (newArr == null) return 2;
            LabelNode lDoSort = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 13));
            guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            guard.add(new InsnNode(Opcodes.ICONST_1));
            guard.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lDoSort));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 13));
            guard.add(new InsnNode(Opcodes.ARETURN));
            guard.add(lDoSort);
            guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            cube.instructions.insertBefore(newArr, guard);
        }
        return 1;
    }

    private static int checkOrPatchExtract(ClassNode cn, String methodName, boolean apply) {
        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if (methodName.equals(mn.name) && ("(L" + EVT + ";)V").equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) return 2;
        if (hasGateAtStart(target)) return 0;
        if (apply) {
            LabelNode lCont = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, EXTRA, M_HAS_ACT, M_HAS_ACT_DESC, false));
            guard.add(new JumpInsnNode(Opcodes.IFNE, lCont));
            guard.add(new InsnNode(Opcodes.RETURN));
            guard.add(lCont);
            guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            target.instructions.insert(guard);
        }
        return 1;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        if ("verify".equals(mode)) {
            for (int i = 1; i < args.length; i++) {
                verifyClassBytes(Files.readAllBytes(Paths.get(args[i])));
            }
            System.out.println("VERIFY_OK");
            System.exit(0);
        }

        Path inExtra = Paths.get(args[1]);
        Path inWorld = Paths.get(args[2]);
        Path inTest6 = Paths.get(args[3]);

        byte[] rawExtra = Files.readAllBytes(inExtra);
        byte[] rawWorld = Files.readAllBytes(inWorld);
        byte[] rawTest6 = Files.readAllBytes(inTest6);

        ClassNode cnExtra = new ClassNode();
        new ClassReader(rawExtra).accept(cnExtra, 0);
        ClassNode cnWorld = new ClassNode();
        new ClassReader(rawWorld).accept(cnWorld, 0);
        ClassNode cnTest6 = new ClassNode();
        new ClassReader(rawTest6).accept(cnTest6, 0);

        boolean apply = "apply".equals(mode);
        int s1 = checkOrPatchExtra(cnExtra, apply);
        int s2 = checkOrPatchExtract(cnWorld, "extractWorld", apply);
        int s3 = checkOrPatchExtract(cnTest6, "extractShapes", apply);

        if (s1 == 2 || s2 == 2 || s3 == 2) {
            System.err.println("Anchor mismatch: extra=" + s1 + " world=" + s2 + " test6=" + s3);
            System.exit(2);
        }

        if (!apply) {
            if (s1 == 0 && s2 == 0 && s3 == 0) {
                System.out.println("ALREADY_PATCHED");
                System.exit(0);
            } else {
                System.out.println("NEEDS_PATCH");
                System.exit(1);
            }
        }

        Path outExtra = Paths.get(args[4]);
        Path outWorld = Paths.get(args[5]);
        Path outTest6 = Paths.get(args[6]);

        if (s1 == 0 && s2 == 0 && s3 == 0) {
            Files.write(outExtra, rawExtra);
            Files.write(outWorld, rawWorld);
            Files.write(outTest6, rawTest6);
            System.out.println("ALREADY_PATCHED");
            System.exit(0);
        }

        byte[] bExtra = rawExtra;
        if (s1 == 1) {
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cnExtra.accept(cw);
            bExtra = cw.toByteArray();
            verifyClassBytes(bExtra);
        }
        byte[] bWorld = rawWorld;
        if (s2 == 1) {
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cnWorld.accept(cw);
            bWorld = cw.toByteArray();
            verifyClassBytes(bWorld);
        }
        byte[] bTest6 = rawTest6;
        if (s3 == 1) {
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cnTest6.accept(cw);
            bTest6 = cw.toByteArray();
            verifyClassBytes(bTest6);
        }

        Files.write(outExtra, bExtra);
        Files.write(outWorld, bWorld);
        Files.write(outTest6, bTest6);
        System.out.println("PATCHED arphex render gate (per-tick activity cache + entitiesOfClassInCube <=1 fast-exit)");
        System.exit(0);
    }
}
"""


def find_jdk_tool(name: str) -> str:
    for base in (os.environ.get("JAVA_HOME"), r"C:\oalgocraft\_build\jdk25"):
        if base:
            cand = Path(base) / "bin" / f"{name}.exe"
            if cand.is_file():
                return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {name}")


def find_asm_jars() -> list[str]:
    root = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    jars: list[str] = []
    for artifact in ("asm", "asm-tree", "asm-analysis"):
        adir = root / artifact
        cands = sorted(
            p for p in adir.rglob(f"{artifact}-9.*.jar")
            if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
        )
        if not cands:
            raise FileNotFoundError(f"Missing OW2 ASM 9.x jar for {artifact}")
        jars.append(str(cands[-1]))
    return jars


def rewrite_jar(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename in updates:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, updates[info.filename])
                else:
                    zout.writestr(info, zin.read(info.filename))
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def compile_helper(td_path: Path, javac: str, cp: str) -> None:
    src_file = td_path / "PatchArphexRenderGate.java"
    src_file.write_text(JAVA_HELPER, encoding="utf-8")
    c_res = subprocess.run(
        [javac, "-cp", cp, "-d", str(td_path), str(src_file)],
        capture_output=True,
        text=True,
    )
    if c_res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{c_res.stderr}")


def run_mode(jar_path: Path, mode: str, td_path: Path, java: str, cp: str) -> tuple[int, str]:
    targets = (CLS_EXTRA, CLS_WORLD, CLS_TEST6)
    try:
        with zipfile.ZipFile(jar_path, "r") as z:
            names = set(z.namelist())
            for t in targets:
                if t not in names:
                    return 2, f"ERROR: missing {t}"
            raw = [z.read(t) for t in targets]
    except zipfile.BadZipFile as exc:
        return 2, f"ERROR: {exc}"

    in_files = [td_path / f"in_{i}.class" for i in range(3)]
    out_files = [td_path / f"out_{i}.class" for i in range(3)]
    for f, b in zip(in_files, raw):
        f.write_bytes(b)
    for f in out_files:
        if f.exists():
            f.unlink()

    cmd = [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchArphexRenderGate", mode, *[str(f) for f in in_files]]
    if mode == "apply":
        cmd.extend(str(f) for f in out_files)
    r_res = subprocess.run(cmd, capture_output=True, text=True)
    msg = (r_res.stdout or r_res.stderr).strip()
    if r_res.returncode != 0:
        return r_res.returncode, msg

    if mode == "apply":
        updates: dict[str, bytes] = {}
        for t, orig_b, of in zip(targets, raw, out_files):
            nb = of.read_bytes()
            if nb != orig_b:
                updates[t] = nb
        if updates:
            rewrite_jar(jar_path, updates)
            msg = f"{msg}\nWROTE {len(updates)} classes -> {jar_path}"
    return 0, msg


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_self_test(jar_path: Path, td_path: Path, java: str, cp: str) -> int:
    work1 = td_path / "test1.jar"
    work2 = td_path / "test2.jar"
    bad_jar = td_path / "neg.jar"
    shutil.copy2(jar_path, work1)
    shutil.copy2(jar_path, work2)
    with zipfile.ZipFile(bad_jar, "w") as zb:
        zb.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")

    rc_neg, _ = run_mode(bad_jar, "check", td_path, java, cp)
    assert rc_neg == 2, f"NEG expected 2, got {rc_neg}"

    rc_a1, _ = run_mode(work1, "apply", td_path, java, cp)
    assert rc_a1 == 0, f"APPLY1 failed: {rc_a1}"
    h1 = sha256_file(work1)

    rc_chk, msg_chk = run_mode(work1, "check", td_path, java, cp)
    assert rc_chk == 0 and "ALREADY_PATCHED" in msg_chk, f"IDEM check failed: {rc_chk} {msg_chk}"

    rc_a2, _ = run_mode(work1, "apply", td_path, java, cp)
    assert rc_a2 == 0 and sha256_file(work1) == h1, "IDEM second apply changed bytes"

    rc_det, _ = run_mode(work2, "apply", td_path, java, cp)
    assert rc_det == 0 and sha256_file(work2) == h1, "DET mismatch across independent applies"

    v_files = []
    with zipfile.ZipFile(work1, "r") as zout:
        assert zout.testzip() is None, "JAR testzip failed"
        for i, t in enumerate((CLS_EXTRA, CLS_WORLD, CLS_TEST6)):
            vf = td_path / f"verify_{i}.class"
            vf.write_bytes(zout.read(t))
            v_files.append(str(vf))

    v_res = subprocess.run(
        [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchArphexRenderGate", "verify", *v_files],
        capture_output=True,
        text=True,
    )
    assert v_res.returncode == 0 and "VERIFY_OK" in v_res.stdout, f"Verify failed: {v_res.stderr}"

    print(f"SELF_TEST PASS: IDEM=OK DET=OK NEG=OK ZIP=OK(testzip=None) VERIFY=OK sha256={h1}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()

    if not args.jar.is_file():
        print(f"ERROR: missing jar {args.jar}", file=sys.stderr)
        return 2

    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    cp = os.pathsep.join(find_asm_jars())

    with tempfile.TemporaryDirectory(prefix="arphex_rgate_") as td:
        td_path = Path(td)
        compile_helper(td_path, javac, cp)
        if args.self_test:
            return run_self_test(args.jar, td_path, java, cp)
        mode = "apply" if args.apply else "check"
        rc, msg = run_mode(args.jar, mode, td_path, java, cp)
        if msg:
            print(msg)
        return rc


if __name__ == "__main__":
    sys.exit(main())
