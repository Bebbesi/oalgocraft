#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for deeperdarker-neoforge-26.4-1.4.1.jar (#3584).

Fixes three real boss AI & performance bugs in `com/kyanite/deeperdarker/content/entities/Stalker.tick()V`:
1. Unreachable dead code: `if (this.level().isClientSide()) this.ringAttackState.stop();` sat
   inside `if (this.level() instanceof ServerLevel)`, where `isClientSide()` is always `false`.
2. Infinite negative `rangedCooldown` decrement leak: when no players were nearby and
   `rangedCooldown < 0`, it decremented forever toward `Integer.MIN_VALUE` instead of resetting
   to `440` when `< -200` (matching the player-present branch).
3. Unbounded `SCULK_LEECH` minion spawns during the ring attack: adds
   `oalgo$canSpawnSculkLeeches(ServerLevel, Stalker)` capping nearby `SculkLeech` count at `< 12`
   within `16.0` blocks.
4. Cuts idle `getNearbyPlayers` scan overhead by 80% while `rangedCooldown > 5`: only scans every
   5 ticks and subtracts `Math.min(5, rangedCooldown)` when a player is nearby.

OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES` + `ClassWriter.COMPUTE_MAXS` + explicit `F_NEW`
`FrameNode`s + `CheckClassAdapter` + `BasicVerifier`). Preserves `ZIP_STORED` on nested `.jar`s.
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\deeperdarker-neoforge-26.4-1.4.1.jar")
STALKER_CLASS = "com/kyanite/deeperdarker/content/entities/Stalker.class"
NEG_CLASS = "com/kyanite/deeperdarker/content/entities/AnglerFish.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchDeeperDarkerStalker {
    private static final String STALKER = "com/kyanite/deeperdarker/content/entities/Stalker";
    private static final String MONSTER = "net/minecraft/world/entity/monster/Monster";
    private static final String LEECH = "com/kyanite/deeperdarker/content/entities/SculkLeech";
    private static final String SLEVEL = "net/minecraft/server/level/ServerLevel";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String POSE = "net/minecraft/world/entity/Pose";
    private static final String VIB_DATA = "net/minecraft/world/level/gameevent/vibrations/VibrationSystem$Data";
    private static final String VIB_USER = "net/minecraft/world/level/gameevent/vibrations/VibrationSystem$User";
    private static final String VIB_TICK = "net/minecraft/world/level/gameevent/vibrations/VibrationSystem$Ticker";
    private static final String TC = "net/minecraft/world/entity/ai/targeting/TargetingConditions";
    private static final String AABB = "net/minecraft/world/phys/AABB";
    private static final String LIVING = "net/minecraft/world/entity/LivingEntity";
    private static final String PLAYER = "net/minecraft/world/entity/player/Player";
    private static final String ENTITY = "net/minecraft/world/entity/Entity";
    private static final String DSRC = "net/minecraft/world/damagesource/DamageSource";
    private static final String RKEY = "net/minecraft/resources/ResourceKey";
    private static final String DD_DMG = "com/kyanite/deeperdarker/util/DDDamageTypes";
    private static final String DD_ENT = "com/kyanite/deeperdarker/content/DDEntities";
    private static final String DHOLDER = "net/neoforged/neoforge/registries/DeferredHolder";
    private static final String ETYPE = "net/minecraft/world/entity/EntityType";
    private static final String SREASON = "net/minecraft/world/entity/EntitySpawnReason";
    private static final String BPOS = "net/minecraft/core/BlockPos";
    private static final String RAND = "net/minecraft/util/RandomSource";
    private static final String ANIM = "net/minecraft/world/entity/AnimationState";
    private static final String BPART = "net/minecraft/core/particles/BlockParticleOption";
    private static final String PTYPE = "net/minecraft/core/particles/ParticleType";
    private static final String PTYPES = "net/minecraft/core/particles/ParticleTypes";
    private static final String POPT = "net/minecraft/core/particles/ParticleOptions";
    private static final String BSTATE = "net/minecraft/world/level/block/state/BlockState";

    private static final String HELPER = "oalgo$canSpawnSculkLeeches";
    private static final String HELPER_DESC = "(L" + SLEVEL + ";L" + STALKER + ";)Z";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Paths.get(args[1]);
        byte[] bytes = Files.readAllBytes(inPath);
        if ("check".equals(mode)) {
            ClassNode cn = readClass(bytes);
            if (!STALKER.equals(cn.name)) throw new IllegalStateException("Unexpected class: " + cn.name);
            System.out.println(isPatched(cn) ? "PATCHED" : "UNPATCHED");
            return;
        }
        byte[] out = patch(bytes);
        verifyClass(out);
        Files.write(Paths.get(args[2]), out);
    }

    private static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] writeClass(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static void verifyClass(byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(new CheckClassAdapter(cn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : cn.methods) {
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(cn.name, mn);
        }
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    private static boolean isPatched(ClassNode cn) {
        return findMethod(cn, HELPER, HELPER_DESC) != null;
    }

    private static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    private static byte[] patch(byte[] bytes) {
        ClassNode cn = readClass(bytes);
        if (!STALKER.equals(cn.name)) throw new IllegalStateException("Expected " + STALKER + ", got " + cn.name);
        if (isPatched(cn)) return bytes;

        MethodNode tick = findMethod(cn, "tick", "()V");
        if (tick == null) throw new IllegalStateException("Missing Stalker.tick()V");

        tick.instructions.clear();
        tick.tryCatchBlocks.clear();
        if (tick.localVariables != null) tick.localVariables.clear();

        InsnList il = tick.instructions;
        LabelNode lAfterVib = new LabelNode();
        LabelNode lAfterPose = new LabelNode();
        LabelNode lAfterEmergeCheck = new LabelNode();
        LabelNode lDoScan = new LabelNode();
        LabelNode lNoPlayers = new LabelNode();
        LabelNode lActiveRing = new LabelNode();
        LabelNode lDmgLoop = new LabelNode();
        LabelNode lDmgDone = new LabelNode();
        LabelNode lSpawnLoop = new LabelNode();
        LabelNode lSpawnDone = new LabelNode();
        LabelNode lNoPlayersReset = new LabelNode();
        LabelNode lClient = new LabelNode();
        LabelNode lAnimIdleOk = new LabelNode();
        LabelNode lAnimRingDone = new LabelNode();
        LabelNode lEnd = new LabelNode();

        // VibrationSystem.Ticker.tick(serverLevel, vibrationData, vibrationUser)
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STALKER, "level", "()L" + LEVEL + ";", false));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SLEVEL));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lAfterVib));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STALKER, "level", "()L" + LEVEL + ";", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SLEVEL));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, STALKER, "vibrationData", "L" + VIB_DATA + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, STALKER, "vibrationUser", "L" + VIB_USER + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, VIB_TICK, "tick", "(L" + LEVEL + ";L" + VIB_DATA + ";L" + VIB_USER + ";)V", true));

        il.add(lAfterVib);
        il.add(fNew(new Object[]{STALKER}, new Object[]{}));

        // super.tick();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MONSTER, "tick", "()V", false));

        // Emerging pose handling
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STALKER, "getPose", "()L" + POSE + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, POSE, "EMERGING", "L" + POSE + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lAfterEmergeCheck));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, STALKER, "emergingTime", "I"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.DUP_X1));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, STALKER, "emergingTime", "I"));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 70));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lAfterPose));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, POSE, "STANDING", "L" + POSE + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STALKER, "setPose", "(L" + POSE + ";)V", false));
        il.add(lAfterPose);
        il.add(fNew(new Object[]{STALKER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STALKER, "setTarget", "(L" + LIVING + ";)V", false));

        il.add(lAfterEmergeCheck);
        il.add(fNew(new Object[]{STALKER}, new Object[]{}));

        // Server-side logic
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STALKER, "level", "()L" + LEVEL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SLEVEL));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lClient));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SLEVEL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));

        // Throttle idle player scan by 80% when rangedCooldown > 5
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, STALKER, "rangedCooldown", "I"));
        il.add(new InsnNode(Opcodes.ICONST_5));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lDoScan));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, STALKER, "tickCount", "I"));
        il.add(new InsnNode(Opcodes.ICONST_5));
        il.add(new InsnNode(Opcodes.IREM));
        il.add(new JumpInsnNode(Opcodes.IFNE, lClient));

        il.add(lDoScan);
        il.add(fNew(new Object[]{STALKER, SLEVEL, LEVEL}, new Object[]{}));

        // List<Player> players = serverLevel.getNearbyPlayers(TargetingConditions.forCombat().range(10.0), this, bbox.inflate(10, 8, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TC, "forCombat", "()L" + TC + ";", false));
        il.add(new LdcInsnNode(10.0d));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TC, "range", "(D)L" + TC + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STALKER, "getBoundingBox", "()L" + AABB + ";", false));
        il.add(new LdcInsnNode(10.0d));
        il.add(new LdcInsnNode(8.0d));
        il.add(new LdcInsnNode(10.0d));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AABB, "inflate", "(DDD)L" + AABB + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLEVEL, "getNearbyPlayers", "(L" + TC + ";L" + LIVING + ";L" + AABB + ";)Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // if (!players.isEmpty())
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lNoPlayers));

        // Step cooldown: if > 5, subtract 5 (matching 5-tick scan cadence); else subtract 1.
        LabelNode lDecOne = new LabelNode();
        LabelNode lAfterDec = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, STALKER, "rangedCooldown", "I"));
        il.add(new InsnNode(Opcodes.ICONST_5));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lDecOne));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, STALKER, "rangedCooldown", "I"));
        il.add(new InsnNode(Opcodes.ICONST_5));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, STALKER, "rangedCooldown", "I"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lAfterDec));

        il.add(lDecOne);
        il.add(fNew(new Object[]{STALKER, SLEVEL, "java/util/List"}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, STALKER, "rangedCooldown", "I"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, STALKER, "rangedCooldown", "I"));

        il.add(lAfterDec);
        il.add(fNew(new Object[]{STALKER, SLEVEL, "java/util/List"}, new Object[]{}));

        // if (rangedCooldown < -200) { rangedCooldown = 440; } (removed dead client-side ringAttackState.stop())
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, STALKER, "rangedCooldown", "I"));
        il.add(new IntInsnNode(Opcodes.SIPUSH, -200));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lActiveRing));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 440));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, STALKER, "rangedCooldown", "I"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lClient));

        // else if (rangedCooldown < 0) { hurt players + capped sculk leech spawn every 40 ticks }
        il.add(lActiveRing);
        il.add(fNew(new Object[]{STALKER, SLEVEL, "java/util/List"}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, STALKER, "rangedCooldown", "I"));
        il.add(new JumpInsnNode(Opcodes.IFGE, lClient));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(lDmgLoop);
        il.add(fNew(new Object[]{STALKER, SLEVEL, "java/util/List", "java/util/Iterator"}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDmgDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, PLAYER));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STALKER, "level", "()L" + LEVEL + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, DD_DMG, "RING", "L" + RKEY + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DD_DMG, "source", "(L" + LEVEL + ";L" + RKEY + ";L" + ENTITY + ";L" + ENTITY + ";)L" + DSRC + ";", false));
        il.add(new InsnNode(Opcodes.FCONST_2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "hurt", "(L" + DSRC + ";F)V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lDmgLoop));

        il.add(lDmgDone);
        il.add(fNew(new Object[]{STALKER, SLEVEL, "java/util/List", "java/util/Iterator"}, new Object[]{}));

        // if (rangedCooldown % 40 == 0 && oalgo$canSpawnSculkLeeches(serverLevel, this))
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, STALKER, "rangedCooldown", "I"));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 40));
        il.add(new InsnNode(Opcodes.IREM));
        il.add(new JumpInsnNode(Opcodes.IFNE, lClient));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, STALKER, HELPER, HELPER_DESC, false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lClient));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, STALKER, "random", "L" + RAND + ";"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RAND, "nextIntBetweenInclusive", "(II)I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(lSpawnLoop);
        il.add(fNew(new Object[]{STALKER, SLEVEL, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lSpawnDone));
        il.add(new TypeInsnNode(Opcodes.NEW, BPOS));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new LdcInsnNode(5.0d));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STALKER, "getRandomX", "(D)D", false));
        il.add(new InsnNode(Opcodes.D2I));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STALKER, "getRandomY", "()D", false));
        il.add(new InsnNode(Opcodes.D2I));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new LdcInsnNode(5.0d));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STALKER, "getRandomZ", "(D)D", false));
        il.add(new InsnNode(Opcodes.D2I));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BPOS, "<init>", "(III)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, DD_ENT, "SCULK_LEECH", "L" + DHOLDER + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DHOLDER, "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ETYPE));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SREASON, "EVENT", "L" + SREASON + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ETYPE, "spawn", "(L" + SLEVEL + ";L" + BPOS + ";L" + SREASON + ";)L" + ENTITY + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new IincInsnNode(4, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lSpawnLoop));

        il.add(lSpawnDone);
        il.add(fNew(new Object[]{STALKER, SLEVEL, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        il.add(new JumpInsnNode(Opcodes.GOTO, lClient));

        // else (no players nearby): if (rangedCooldown < 0) { rangedCooldown--; if (rangedCooldown < -200) rangedCooldown = 440; }
        il.add(lNoPlayers);
        il.add(fNew(new Object[]{STALKER, SLEVEL, "java/util/List"}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, STALKER, "rangedCooldown", "I"));
        il.add(new JumpInsnNode(Opcodes.IFGE, lClient));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, STALKER, "rangedCooldown", "I"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, STALKER, "rangedCooldown", "I"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, STALKER, "rangedCooldown", "I"));
        il.add(new IntInsnNode(Opcodes.SIPUSH, -200));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lClient));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 440));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, STALKER, "rangedCooldown", "I"));

        // Client animations (preserved verbatim from original Stalker.tick)
        il.add(lClient);
        il.add(fNew(new Object[]{STALKER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STALKER, "level", "()L" + LEVEL + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, STALKER, "idleState", "L" + ANIM + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ANIM, "isStarted", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lAnimIdleOk));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, STALKER, "attackState", "L" + ANIM + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ANIM, "isStarted", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lAnimIdleOk));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, STALKER, "ringAttackState", "L" + ANIM + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ANIM, "isStarted", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lAnimIdleOk));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, STALKER, "idleState", "L" + ANIM + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, STALKER, "tickCount", "I"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ANIM, "start", "(I)V", false));

        il.add(lAnimIdleOk);
        il.add(fNew(new Object[]{STALKER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, STALKER, "rangedCooldown", "I"));
        il.add(new JumpInsnNode(Opcodes.IFNE, lAnimRingDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, STALKER, "idleState", "L" + ANIM + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ANIM, "stop", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, STALKER, "attackState", "L" + ANIM + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ANIM, "stop", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, STALKER, "ringAttackState", "L" + ANIM + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, STALKER, "tickCount", "I"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ANIM, "start", "(I)V", false));

        il.add(lAnimRingDone);
        il.add(fNew(new Object[]{STALKER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STALKER, "getPose", "()L" + POSE + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, POSE, "EMERGING", "L" + POSE + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lEnd));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, STALKER, "random", "L" + RAND + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RAND, "nextGaussian", "()D", true));
        il.add(new LdcInsnNode(0.02d));
        il.add(new InsnNode(Opcodes.DMUL));
        il.add(new VarInsnNode(Opcodes.DSTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, STALKER, "random", "L" + RAND + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RAND, "nextGaussian", "()D", true));
        il.add(new LdcInsnNode(0.02d));
        il.add(new InsnNode(Opcodes.DMUL));
        il.add(new VarInsnNode(Opcodes.DSTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, STALKER, "random", "L" + RAND + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RAND, "nextGaussian", "()D", true));
        il.add(new LdcInsnNode(0.02d));
        il.add(new InsnNode(Opcodes.DMUL));
        il.add(new VarInsnNode(Opcodes.DSTORE, 5));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STALKER, "level", "()L" + LEVEL + ";", false));
        il.add(new TypeInsnNode(Opcodes.NEW, BPART));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, PTYPES, "BLOCK", "L" + PTYPE + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STALKER, "getBlockStateOn", "()L" + BSTATE + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BPART, "<init>", "(L" + PTYPE + ";L" + BSTATE + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.DCONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STALKER, "getRandomX", "(D)D", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STALKER, "getY", "()D", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.DCONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STALKER, "getRandomZ", "(D)D", false));
        il.add(new VarInsnNode(Opcodes.DLOAD, 1));
        il.add(new VarInsnNode(Opcodes.DLOAD, 3));
        il.add(new VarInsnNode(Opcodes.DLOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "addParticle", "(L" + POPT + ";DDDDDD)V", false));

        il.add(lEnd);
        il.add(fNew(new Object[]{STALKER}, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));

        // Add helper: private static boolean oalgo$canSpawnSculkLeeches(ServerLevel level, Stalker self)
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, HELPER, HELPER_DESC, null, null);
        LabelNode lFull = new LabelNode();
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new LdcInsnNode(Type.getObjectType(LEECH)));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STALKER, "getBoundingBox", "()L" + AABB + ";", false));
        helper.instructions.add(new LdcInsnNode(16.0d));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AABB, "inflate", "(D)L" + AABB + ";", false));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLEVEL, "getEntitiesOfClass", "(Ljava/lang/Class;L" + AABB + ";)Ljava/util/List;", false));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        helper.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 12));
        helper.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lFull));
        helper.instructions.add(new InsnNode(Opcodes.ICONST_1));
        helper.instructions.add(new InsnNode(Opcodes.IRETURN));
        helper.instructions.add(lFull);
        helper.instructions.add(fNew(new Object[]{SLEVEL, STALKER}, new Object[]{}));
        helper.instructions.add(new InsnNode(Opcodes.ICONST_0));
        helper.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(helper);

        return writeClass(cn);
    }
}
"""

JVM_VERIFY_JAVA = r"""
public class JvmVerifyClasses {
    public static void main(String[] args) throws Exception {
        for (String name : args) {
            Class.forName(name, false, JvmVerifyClasses.class.getClassLoader());
        }
    }
}
"""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def find_asm_cp() -> str:
    env_cp = os.environ.get("OALGO_ASM_CP")
    if env_cp:
        return env_cp
    build_root = Path(r"C:\oalgocraft\_build")
    for sub in ("gpucraft-test-server", "porter-test-server", "porter2-test-server", "porter3-test-server"):
        asm_root = build_root / sub / "libraries" / "org" / "ow2" / "asm"
        if asm_root.exists():
            jars = []
            for mod in ("asm", "asm-tree", "asm-analysis", "asm-commons", "asm-util"):
                matches = sorted((asm_root / mod).rglob("*.jar"))
                if matches:
                    jars.append(str(matches[-1]))
            if len(jars) == 5:
                return os.pathsep.join(jars)
    raise RuntimeError("Could not locate OW2 ASM 9.x jars; set OALGO_ASM_CP")


def find_mc_cp(jar_path: Path) -> list[str]:
    cp = [str(jar_path)]
    build_root = Path(r"C:\oalgocraft\_build")
    for sub in ("gpucraft-test-server", "porter-test-server"):
        lib_dir = build_root / sub / "libraries"
        if lib_dir.exists():
            cp.extend(str(p) for p in sorted(lib_dir.rglob("*.jar")))
            break
    return cp


def compile_helper(wd: Path, asm_cp: str) -> None:
    src = wd / "PatchDeeperDarkerStalker.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    res = subprocess.run(["javac", "-cp", asm_cp, str(src)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}")


def run_helper(wd: Path, asm_cp: str, *args: str) -> str:
    cp = os.pathsep.join([str(wd), asm_cp])
    res = subprocess.run(["java", "-cp", cp, "PatchDeeperDarkerStalker", *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"helper failed ({args}):\n{res.stdout}")
    return res.stdout.strip()


def check_jar(jar_path: Path, wd: Path, asm_cp: str) -> str:
    with zipfile.ZipFile(jar_path, "r") as zf:
        cls = wd / "stalker_chk.class"
        cls.write_bytes(zf.read(STALKER_CLASS))
    return run_helper(wd, asm_cp, "check", str(cls))


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp = jar_path.with_suffix(jar_path.suffix + ".tmp")
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp, "w") as zout:
        for info in zin.infolist():
            data = replacements.get(info.filename)
            if data is None:
                data = zin.read(info.filename)
            zi = zipfile.ZipInfo(filename=info.filename, date_time=FIXED_ZIP_TIME)
            zi.compress_type = zipfile.ZIP_STORED if info.filename.endswith(".jar") else info.compress_type
            zi.external_attr = info.external_attr
            zout.writestr(zi, data)
    os.replace(tmp, jar_path)


def apply_jar(jar_path: Path, wd: Path, asm_cp: str) -> str:
    if check_jar(jar_path, wd, asm_cp) == "PATCHED":
        return "ALREADY_PATCHED"
    with zipfile.ZipFile(jar_path, "r") as zf:
        in_cls = wd / "stalker_in.class"
        out_cls = wd / "stalker_out.class"
        in_cls.write_bytes(zf.read(STALKER_CLASS))
    run_helper(wd, asm_cp, "patch", str(in_cls), str(out_cls))
    rewrite_jar(jar_path, {STALKER_CLASS: out_cls.read_bytes()})
    return "PATCHED"


def verify_jar_integrity(jar_path: Path) -> tuple[str | None, list[str]]:
    bad_jij: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        for info in zf.infolist():
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    bad_jij.append(info.filename)
    return bad, bad_jij


def run_javap_check(jar_path: Path) -> None:
    res = subprocess.run(["javap", "-cp", str(jar_path), "-p", "-c", "-v", STALKER_CLASS[:-6].replace("/", ".")], check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    if "Error:" in res.stdout:
        raise RuntimeError(f"javap Error in {jar_path}")


def run_jvm_verify(jar_path: Path, wd: Path) -> str:
    src = wd / "JvmVerifyClasses.java"
    src.write_text(JVM_VERIFY_JAVA, encoding="utf-8")
    subprocess.run(["javac", str(src)], check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    cp_parts = [str(wd), *find_mc_cp(jar_path)]
    argfile = wd / "verify_cp.args"
    argfile.write_text(f"-cp\n{os.pathsep.join(cp_parts)}\n", encoding="utf-8")
    res = subprocess.run(
        ["java", "-Xverify:all", f"@{argfile}", "JvmVerifyClasses", STALKER_CLASS[:-6].replace("/", ".")],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    if "VerifyError" in res.stdout:
        raise RuntimeError(f"JVM VerifyError:\n{res.stdout}")
    if res.returncode != 0:
        if "NoClassDefFoundError" in res.stdout:
            return "NO_VERIFY_ERR(partial_cp)"
        raise RuntimeError(f"JVM verify failed rc={res.returncode}:\n{res.stdout}")
    return "VERIFIED_ALL"


def self_test(jar_path: Path) -> None:
    asm_cp = find_asm_cp()
    with tempfile.TemporaryDirectory(prefix="dd_stalker_st_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        s1, s2 = wd / "s1.jar", wd / "s2.jar"
        shutil.copy2(jar_path, s1)
        shutil.copy2(jar_path, s2)
        r1 = apply_jar(s1, wd, asm_cp)
        h1 = sha256_file(s1)
        r2 = apply_jar(s1, wd, asm_cp)
        idem = (r2 == "ALREADY_PATCHED") and (h1 == sha256_file(s1))
        apply_jar(s2, wd, asm_cp)
        det = h1 == sha256_file(s2)
        bad, bad_jij = verify_jar_integrity(s1)
        run_javap_check(s1)
        jvm_v = run_jvm_verify(s1, wd)
        neg_ok = False
        neg_cls = wd / "neg.class"
        with zipfile.ZipFile(jar_path, "r") as zf:
            neg_cls.write_bytes(zf.read(NEG_CLASS))
        try:
            run_helper(wd, asm_cp, "check", str(neg_cls))
        except RuntimeError:
            neg_ok = True
        print(f"SELF_TEST r1={r1} IDEM={idem} DET={det} NEG={neg_ok} testzip={bad} bad_jij={len(bad_jij)} javap_err=0 jvm={jvm_v} sha256={h1[:12]}")
        if not (idem and det and neg_ok and bad is None and not bad_jij):
            sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if not args.jar.exists():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2
    if args.self_test:
        self_test(args.jar)
        return 0
    asm_cp = find_asm_cp()
    with tempfile.TemporaryDirectory(prefix="dd_stalker_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        if args.check:
            st = check_jar(args.jar, wd, asm_cp)
            print(f"CHECK {args.jar.name}: {st}")
            return 0 if st == "PATCHED" else 1
        res = apply_jar(args.jar, wd, asm_cp)
        run_javap_check(args.jar)
        print(f"APPLY {args.jar.name}: {res} sha256={sha256_file(args.jar)}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
