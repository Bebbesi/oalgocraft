#!/usr/bin/env python3
"""Idempotent, deterministic OW2 ASM 9.x + lossless asset patcher for dimension suites (MC 26.4).

Targets (4 JARs):
  1. Aether-Suite-26.4.jar
     - assets/aether/sounds.json: set "stream": true on aether:portal/travel (~1.7 MB PCM)
     - Strip 6 verified 0-reference OGGs (1.57 MB) + 0-ref dup title/deep_aether.png (200 KB)
     - com/aetherteam/aether/client/AetherColorResolvers$1.colorInWorld: cache single
       oalgo$safeGetBlockState(world, belowPos) lookup instead of calling it twice per grass/fern
  2. TwilightForest-Suite-26.4.jar
     - assets/twilightforest/sounds.json: set "stream": true on random/beanstalk_grow (~1.4 MB PCM)
     - Strip 3 verified 0-reference OGGs (142 KB) + 0-ref glow_overlay.png (76.5 KB)
     - twilightforest/block/entity/GhastTrapBlockEntity.tickInactive: throttle idle entity scan
       (when dyingGhasts.isEmpty()) to 1 in 5 ticks (counter % 5 == 0), cutting 80% idle scans
     - twilightforest/entity/ai/goal/QuestRamEatWoolGoal.canUse: throttle to tickCount % 10 == 0
       and replace Comparator/List.sort with zero-alloc nearest-item loop
     - twilightforest/entity/ai/goal/PanicOnFlockDeathGoal.canUse: throttle idle scan
       (!panicking) to tickCount % 10 == 0 (matching sibling FlockToSameKindGoal)
     - twilightforest/util/features/FeatureUtil.isAreaSuitable: reuse one MutableBlockPos and
       call getBlockState once per (dx, dy, dz) instead of up to 3x (isEmptyBlock/canBeReplaced/liquid)
  3. The_Undergarden-26.4-0.9.9.jar
     - assets/undergarden/sounds.json: set "stream": true on all 22 sound entries whose OGG is
       >= 100 KB (~43.0 MB uncompressed OpenAL PCM eliminated, keeping <100 KB SFX non-streaming)
     - quek/undergarden/client/event/UGClientRegistrationEvents.registerBlockColors: drop the 2
       dead duplicate GLOOMGOURD_STEM/GLOOMGOURD_STEM_ATTACHED entries immediately overwritten below
     - quek/undergarden/block/{ShardTorchBlock,ShardWallTorchBlock,CarvedGloomgourdShardBlock}.tick:
       replace capturing Consumer lambda + list.forEach + per-entity Vec3/DamageSource creation
       with zero-alloc indexed loop computing center & DamageSource once when non-empty
  4. deeperdarker-neoforge-26.4-1.4.1.jar
     - Strip leaked datagen .cache/ entries (16 files, 188 KB raw)
     - Downscale banner.png (4094x1678 RGBA, 27.5 MB decoded) -> 512px wide (aspect-preserving)
     - assets/deeperdarker/sounds.json: set "stream": true on otherside{1,2,3} (~3.9 MB PCM)
     - com/kyanite/deeperdarker/mixin/VibrationListenerMixin.handleGameEvent: insert early
       RETURN immediately after the first 3 cir.setReturnValue(Boolean.FALSE) calls

No lossy audio re-encoding (no ffmpeg). Uses ClassReader.EXPAND_FRAMES +
ClassWriter(COMPUTE_MAXS) with explicit F_FULL FrameNodes (never COMPUTE_FRAMES), verified
with CheckClassAdapter + BasicVerifier.

Usage:
  py -3.14 port/tools/patch_opt_dimensions_a_26_4.py --check --mods <mods_dir>
  py -3.14 port/tools/patch_opt_dimensions_a_26_4.py --apply --mods <mods_dir>

Exit codes:
  0: patched / already patched
  1: unpatched under --check or runtime error
  2: bytecode/data precondition mismatch
"""

from __future__ import annotations

import argparse
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any

from jar_tools import find_asm_jars, find_java_tools, sha256_file, verify_zip_integrity

try:
    from PIL import Image
except ImportError:
    Image = None  # type: ignore[assignment]

AETHER_JAR = "Aether-Suite-26.4.jar"
TF_JAR = "TwilightForest-Suite-26.4.jar"
UG_JAR = "The_Undergarden-26.4-0.9.9.jar"
DD_JAR = "deeperdarker-neoforge-26.4-1.4.1.jar"

ALL_JARS = (AETHER_JAR, TF_JAR, UG_JAR, DD_JAR)

AETHER_DELETE = (
    "assets/deep_aether/sounds/menu_mono.ogg",
    "assets/deep_aether/sounds/victory_jingle.ogg",
    "assets/deep_aether/sounds/entity/eots/shoot_1.ogg",
    "assets/deep_aether/sounds/entity/eots/shoot_2.ogg",
    "assets/deep_aether/sounds/blade_of_luck_damage_1.ogg",
    "assets/aether/sounds/entity/aerbunny/land.ogg",
    "assets/deep_aether/textures/gui/title/deep_aether.png",
)

TF_DELETE = (
    "assets/twilightforest/sounds/mob/ur_ghast/trap_active.ogg",
    "assets/twilightforest/sounds/mob/mosquito/mosquito.ogg",
    "assets/twilightforest/sounds/mob/kobold/shorfle.ogg",
    "assets/twilightforest/textures/gui/glow_overlay.png",
)

UG_STREAM_MIN_BYTES = 100_000
UG_STREAM_EVENTS = (
    "ambient.mood",
    "ambient.frost_mood",
    "ambient.bog_addition",
    "block.undergarden_portal.travel",
    "entity.forgotten_guardian.death",
)

DD_BANNER_MAX_WIDTH = 512

CLASS_SPECS: dict[str, tuple[tuple[str, str], ...]] = {
    AETHER_JAR: (
        ("aether_color", "com/aetherteam/aether/client/AetherColorResolvers$1.class"),
    ),
    TF_JAR: (
        ("tf_ghast_trap", "twilightforest/block/entity/GhastTrapBlockEntity.class"),
        ("tf_quest_ram", "twilightforest/entity/ai/goal/QuestRamEatWoolGoal.class"),
        ("tf_panic_flock", "twilightforest/entity/ai/goal/PanicOnFlockDeathGoal.class"),
        ("tf_feature_util", "twilightforest/util/features/FeatureUtil.class"),
    ),
    UG_JAR: (
        ("ug_colors", "quek/undergarden/client/event/UGClientRegistrationEvents.class"),
        ("ug_shard_torch", "quek/undergarden/block/ShardTorchBlock.class"),
        ("ug_shard_wall_torch", "quek/undergarden/block/ShardWallTorchBlock.class"),
        ("ug_gloomgourd_shard", "quek/undergarden/block/CarvedGloomgourdShardBlock.class"),
    ),
    DD_JAR: (
        ("dd_vibration", "com/kyanite/deeperdarker/mixin/VibrationListenerMixin.class"),
    ),
}

JAVA_PATCHER_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchOptDimensionsA {
    private static final String OBJ = "java/lang/Object";
    private static final String LIST = "java/util/List";
    private static final String BLOCK = "net/minecraft/world/level/block/Block";
    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String MUTABLE_POS = "net/minecraft/core/BlockPos$MutableBlockPos";
    private static final String VEC3 = "net/minecraft/world/phys/Vec3";
    private static final String VEC3I = "net/minecraft/core/Vec3i";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    private static final String WG_LEVEL = "net/minecraft/world/level/WorldGenLevel";
    private static final String ENTITY = "net/minecraft/world/entity/Entity";
    private static final String LIVING = "net/minecraft/world/entity/LivingEntity";
    private static final String ITEM_ENTITY = "net/minecraft/world/entity/item/ItemEntity";
    private static final String DAMAGE_SOURCE = "net/minecraft/world/damagesource/DamageSource";
    private static final String CIR = "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable";

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: PatchOptDimensionsA <check|apply> <spec> <in.class> [out.class]");
            System.exit(1);
        }
        String mode = args[0];
        String spec = args[1];
        byte[] input = Files.readAllBytes(Paths.get(args[2]));
        ClassNode cn = readClass(input);

        if ("check".equals(mode)) {
            boolean patched = isPatched(spec, cn);
            System.out.println(patched ? "PATCHED" : "UNPATCHED");
            return;
        }
        if (!"apply".equals(mode) || args.length < 4) {
            throw new IllegalArgumentException("Bad args");
        }
        byte[] out;
        if (isPatched(spec, cn)) {
            out = input;
        } else {
            out = applyPatch(spec, cn);
            verifyClass(out);
        }
        Files.write(Paths.get(args[3]), out);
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

    private static void verifyClass(byte[] bytes) {
        ClassReader cr = new ClassReader(bytes);
        // Structural bytecode + attribute + frame checks (no MC classpath needed)
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), ClassReader.EXPAND_FRAMES);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : cn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + cn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && (desc == null || desc.equals(mn.desc))) {
                return mn;
            }
        }
        return null;
    }

    private static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name)) return true;
        }
        return false;
    }

    private static boolean isReal(AbstractInsnNode n) {
        int t = n.getType();
        return t != AbstractInsnNode.LABEL && t != AbstractInsnNode.LINE && t != AbstractInsnNode.FRAME;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode p = n.getPrevious();
        while (p != null && !isReal(p)) p = p.getPrevious();
        return p;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode p = n.getNext();
        while (p != null && !isReal(p)) p = p.getNext();
        return p;
    }

    private static boolean isIntConst(AbstractInsnNode n, int val) {
        if (n == null) return false;
        int op = n.getOpcode();
        if (val >= -1 && val <= 5) return op == Opcodes.ICONST_0 + val;
        if (n instanceof IntInsnNode iin && (op == Opcodes.BIPUSH || op == Opcodes.SIPUSH)) {
            return iin.operand == val;
        }
        if (n instanceof LdcInsnNode ldc && ldc.cst instanceof Integer iv) {
            return iv == val;
        }
        return false;
    }

    private static void precondition(boolean ok, String msg) {
        if (!ok) {
            System.err.println("PRECONDITION_MISMATCH: " + msg);
            System.exit(2);
        }
    }

    private static boolean isPatched(String spec, ClassNode cn) {
        switch (spec) {
            case "aether_color": {
                MethodNode mn = findMethod(cn, "colorInWorld", null);
                precondition(mn != null, "Missing colorInWorld in " + cn.name);
                int calls = 0;
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && "oalgo$safeGetBlockState".equals(mi.name)) calls++;
                }
                return calls == 1;
            }
            case "tf_ghast_trap":
                return hasMethod(cn, "oalgo$shouldRunIdleTick");
            case "tf_quest_ram":
                return hasMethod(cn, "oalgo$pickNearestWool");
            case "tf_panic_flock": {
                MethodNode mn = findMethod(cn, "canUse", "()Z");
                precondition(mn != null, "Missing canUse in " + cn.name);
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof FieldInsnNode fi && "tickCount".equals(fi.name)) return true;
                }
                return false;
            }
            case "tf_feature_util": {
                MethodNode mn = findMethod(cn, "isAreaSuitable", "(L" + WG_LEVEL + ";L" + BLOCK_POS + ";IIIZ)Z");
                precondition(mn != null, "Missing isAreaSuitable in " + cn.name);
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof TypeInsnNode ti && MUTABLE_POS.equals(ti.desc)) return true;
                }
                return false;
            }
            case "ug_colors": {
                MethodNode mn = findMethod(cn, "registerBlockColors", null);
                precondition(mn != null, "Missing registerBlockColors in " + cn.name);
                int stemCount = 0;
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof FieldInsnNode fi && "GLOOMGOURD_STEM".equals(fi.name)) stemCount++;
                }
                return stemCount == 1;
            }
            case "ug_shard_torch":
            case "ug_shard_wall_torch":
            case "ug_gloomgourd_shard":
                return hasMethod(cn, "oalgo$damageRotspawn");
            case "dd_vibration": {
                MethodNode mn = findMethod(cn, "handleGameEvent", null);
                precondition(mn != null, "Missing handleGameEvent in " + cn.name);
                int setRet = 0;
                int withRet = 0;
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && CIR.equals(mi.owner) && "setReturnValue".equals(mi.name)) {
                        setRet++;
                        AbstractInsnNode nx = nextReal(n);
                        if (nx != null && nx.getOpcode() == Opcodes.RETURN) withRet++;
                    }
                }
                precondition(setRet >= 4, "Expected >=4 setReturnValue in VibrationListenerMixin, got " + setRet);
                return withRet == setRet;
            }
            default:
                throw new IllegalArgumentException("Unknown spec: " + spec);
        }
    }

    private static byte[] applyPatch(String spec, ClassNode cn) {
        switch (spec) {
            case "aether_color": return patchAetherColor(cn);
            case "tf_ghast_trap": return patchTfGhastTrap(cn);
            case "tf_quest_ram": return patchTfQuestRam(cn);
            case "tf_panic_flock": return patchTfPanicFlock(cn);
            case "tf_feature_util": return patchTfFeatureUtil(cn);
            case "ug_colors": return patchUgColors(cn);
            case "ug_shard_torch":
            case "ug_shard_wall_torch":
            case "ug_gloomgourd_shard":
                return patchUgShardBlock(cn);
            case "dd_vibration": return patchDdVibration(cn);
            default:
                throw new IllegalArgumentException("Unknown spec: " + spec);
        }
    }

    // 1. AetherColorResolvers$1.colorInWorld: cache single oalgo$safeGetBlockState call in slot 6
    private static byte[] patchAetherColor(ClassNode cn) {
        String desc = "(L" + BLOCK_STATE + ";Lnet/minecraft/client/renderer/block/BlockAndTintGetter;L" + BLOCK_POS + ";)I";
        MethodNode mn = findMethod(cn, "colorInWorld", desc);
        precondition(mn != null, "AetherColorResolvers$1.colorInWorld signature mismatch");

        List<MethodInsnNode> calls = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "oalgo$safeGetBlockState".equals(mi.name)) {
                calls.add(mi);
            }
        }
        precondition(calls.size() == 2, "Expected 2 oalgo$safeGetBlockState calls, found " + calls.size());

        MethodInsnNode c1 = calls.get(0);
        MethodInsnNode c2 = calls.get(1);
        AbstractInsnNode p2 = prevReal(c2);
        AbstractInsnNode p1 = p2 != null ? prevReal(p2) : null;
        precondition(p1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 2, "Expected ALOAD 2 before 2nd safeGetBlockState");
        precondition(p2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD && v2.var == 5, "Expected ALOAD 5 before 2nd safeGetBlockState");

        InsnList ins = new InsnList();
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 6));
        mn.instructions.insert(c1, ins);

        // Replace ALOAD 2; ALOAD 5; INVOKESTATIC c2 with ALOAD 6
        mn.instructions.insertBefore(p1, new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.remove(p1);
        mn.instructions.remove(p2);
        mn.instructions.remove(c2);

        // Ensure frame at/after c2 target includes slot 6 = BlockState (keep F_NEW for EXPAND_FRAMES)
        List<FrameNode> framesToUpdate = new ArrayList<>();
        for (AbstractInsnNode n = c1.getNext(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn) {
                framesToUpdate.add(fn);
            }
        }
        for (FrameNode fn : framesToUpdate) {
            fn.type = Opcodes.F_NEW;
            fn.local = new ArrayList<>(Arrays.asList(
                cn.name,
                BLOCK_STATE,
                "net/minecraft/client/renderer/block/BlockAndTintGetter",
                BLOCK_POS,
                BLOCK_POS,
                BLOCK_POS,
                BLOCK_STATE
            ));
            fn.stack = new ArrayList<>();
        }
        return writeClass(cn);
    }

    // 2. GhastTrapBlockEntity.tickInactive: throttle idle scans (dyingGhasts empty) to 1 in 5 ticks
    private static byte[] patchTfGhastTrap(ClassNode cn) {
        String self = "twilightforest/block/entity/GhastTrapBlockEntity";
        String tickDesc = "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + BLOCK_STATE + ";L" + self + ";)V";
        MethodNode mn = findMethod(cn, "tickInactive", tickDesc);
        precondition(mn != null, "GhastTrapBlockEntity.tickInactive missing");

        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$shouldRunIdleTick",
            "(L" + self + ";)Z",
            null, null
        );
        LabelNode lRun = new LabelNode();
        LabelNode lSkip = new LabelNode();
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, self, "dyingGhasts", "L" + LIST + ";"));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lRun));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, self, "counter", "I"));
        helper.instructions.add(new InsnNode(Opcodes.ICONST_1));
        helper.instructions.add(new InsnNode(Opcodes.IADD));
        helper.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));
        helper.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        helper.instructions.add(new InsnNode(Opcodes.ICONST_5));
        helper.instructions.add(new InsnNode(Opcodes.IREM));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFNE, lSkip));
        // Will proceed to original body which does counter++ -> leave counter = c - 1 so it lands on exact c (multiple of 5)
        helper.instructions.add(lRun);
        helper.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{self}, 0, new Object[0]));
        helper.instructions.add(new InsnNode(Opcodes.ICONST_1));
        helper.instructions.add(new InsnNode(Opcodes.IRETURN));
        helper.instructions.add(lSkip);
        helper.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{self, Opcodes.INTEGER}, 0, new Object[0]));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        helper.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, self, "counter", "I"));
        helper.instructions.add(new InsnNode(Opcodes.ICONST_0));
        helper.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(helper);

        LabelNode lProceed = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 4));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, self, "oalgo$shouldRunIdleTick", "(L" + self + ";)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lProceed));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lProceed);
        guard.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{self, LEVEL, BLOCK_POS, BLOCK_STATE, self}, 0, new Object[0]));
        mn.instructions.insert(guard);
        return writeClass(cn);
    }

    // 3. QuestRamEatWoolGoal.canUse: throttle tickCount % 10 == 0 + zero-alloc nearest-item pick
    private static byte[] patchTfQuestRam(ClassNode cn) {
        String self = "twilightforest/entity/ai/goal/QuestRamEatWoolGoal";
        String ram = "twilightforest/entity/passive/QuestRam";
        MethodNode mn = findMethod(cn, "canUse", "()Z");
        precondition(mn != null, "QuestRamEatWoolGoal.canUse missing");

        // Locate sort call right after getEntitiesOfClass
        MethodInsnNode sortCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && LIST.equals(mi.owner) && "sort".equals(mi.name)) {
                sortCall = mi;
                break;
            }
        }
        precondition(sortCall != null, "QuestRamEatWoolGoal.canUse missing List.sort");

        // Add helper: oalgo$pickNearestWool(List<ItemEntity>, QuestRam) -> ItemEntity
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$pickNearestWool",
            "(L" + LIST + ";L" + ram + ";)L" + ITEM_ENTITY + ";",
            null, null
        );
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lDone = new LabelNode();
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
        helper.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2)); // size
        helper.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        helper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3)); // best
        helper.instructions.add(new LdcInsnNode(Double.MAX_VALUE));
        helper.instructions.add(new VarInsnNode(Opcodes.DSTORE, 4)); // bestDist (slots 4,5)
        helper.instructions.add(new InsnNode(Opcodes.ICONST_0));
        helper.instructions.add(new VarInsnNode(Opcodes.ISTORE, 6)); // i
        helper.instructions.add(lLoop);
        helper.instructions.add(new FrameNode(Opcodes.F_FULL, 6,
            new Object[]{LIST, ram, Opcodes.INTEGER, ITEM_ENTITY, Opcodes.DOUBLE, Opcodes.INTEGER}, 0, new Object[0]));
        helper.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
        helper.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        helper.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
        helper.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_ENTITY));
        helper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7)); // cur
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ram, "distanceToSqr", "(L" + ENTITY + ";)D", false));
        helper.instructions.add(new VarInsnNode(Opcodes.DSTORE, 8)); // d (slots 8,9)
        helper.instructions.add(new VarInsnNode(Opcodes.DLOAD, 8));
        helper.instructions.add(new VarInsnNode(Opcodes.DLOAD, 4));
        helper.instructions.add(new InsnNode(Opcodes.DCMPG));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFGE, lNext));
        helper.instructions.add(new VarInsnNode(Opcodes.DLOAD, 8));
        helper.instructions.add(new VarInsnNode(Opcodes.DSTORE, 4));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        helper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        helper.instructions.add(lNext);
        helper.instructions.add(new FrameNode(Opcodes.F_FULL, 6,
            new Object[]{LIST, ram, Opcodes.INTEGER, ITEM_ENTITY, Opcodes.DOUBLE, Opcodes.INTEGER}, 0, new Object[0]));
        helper.instructions.add(new IincInsnNode(6, 1));
        helper.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        helper.instructions.add(lDone);
        helper.instructions.add(new FrameNode(Opcodes.F_FULL, 6,
            new Object[]{LIST, ram, Opcodes.INTEGER, ITEM_ENTITY, Opcodes.DOUBLE, Opcodes.INTEGER}, 0, new Object[0]));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        helper.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);

        // Locate getEntitiesOfClass call -> ASTORE 1
        AbstractInsnNode getEnt = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "getEntitiesOfClass".equals(mi.name)) {
                getEnt = n;
                break;
            }
        }
        precondition(getEnt != null, "QuestRamEatWoolGoal.canUse missing getEntitiesOfClass");
        AbstractInsnNode astore1 = nextReal(getEnt);
        precondition(astore1 instanceof VarInsnNode va && va.getOpcode() == Opcodes.ASTORE && va.var == 1,
            "Expected ASTORE 1 after getEntitiesOfClass");

        // Rebuild method cleanly preserving exact predicate lambda (InvokeDynamic #0:test)
        InvokeDynamicInsnNode predIdy = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InvokeDynamicInsnNode idy && "test".equals(idy.name)) {
                predIdy = idy;
                break;
            }
        }
        precondition(predIdy != null, "QuestRamEatWoolGoal.canUse missing predicate invokedynamic");
        MethodInsnNode getEntMi = (MethodInsnNode) getEnt;

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        LabelNode lScan = new LabelNode();
        LabelNode lFound = new LabelNode();
        // Throttle: if (this.ram.tickCount % 10 != 0) return false;
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, self, "ram", "L" + ram + ";"));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, ram, "tickCount", "I"));
        mn.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 10));
        mn.instructions.add(new InsnNode(Opcodes.IREM));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lScan));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions.add(lScan);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{self}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, self, "ram", "L" + ram + ";"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ram, "level", "()L" + LEVEL + ";", false));
        mn.instructions.add(new LdcInsnNode(Type.getType("L" + ITEM_ENTITY + ";")));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, self, "ram", "L" + ram + ";"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ram, "getBoundingBox", "()Lnet/minecraft/world/phys/AABB;", false));
        mn.instructions.add(new LdcInsnNode(16.0d));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/AABB", "inflate", "(D)Lnet/minecraft/world/phys/AABB;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(predIdy.clone(new HashMap<>()));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getEntitiesOfClass", getEntMi.desc, false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, self, "ram", "L" + ram + ";"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, self, "oalgo$pickNearestWool",
            "(L" + LIST + ";L" + ram + ";)L" + ITEM_ENTITY + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lFound));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions.add(lFound);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{self, ITEM_ENTITY}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, self, "targetItem", "L" + ITEM_ENTITY + ";"));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        return writeClass(cn);
    }

    // 4. PanicOnFlockDeathGoal.canUse: throttle !panicking entity scan to tickCount % 10 == 0
    private static byte[] patchTfPanicFlock(ClassNode cn) {
        String self = "twilightforest/entity/ai/goal/PanicOnFlockDeathGoal";
        String mob = "net/minecraft/world/entity/PathfinderMob";
        MethodNode mn = findMethod(cn, "canUse", "()Z");
        precondition(mn != null, "PanicOnFlockDeathGoal.canUse missing");

        VarInsnNode store1 = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vn && vn.getOpcode() == Opcodes.ISTORE && vn.var == 1) {
                store1 = vn;
                break;
            }
        }
        precondition(store1 != null, "PanicOnFlockDeathGoal.canUse missing ISTORE 1");

        LabelNode lScan = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ILOAD, 1));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lScan));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, self, "flockCreature", "L" + mob + ";"));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, mob, "tickCount", "I"));
        guard.add(new IntInsnNode(Opcodes.BIPUSH, 10));
        guard.add(new InsnNode(Opcodes.IREM));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lScan));
        guard.add(new InsnNode(Opcodes.ICONST_0));
        guard.add(new InsnNode(Opcodes.IRETURN));
        guard.add(lScan);
        guard.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{self, Opcodes.INTEGER}, 0, new Object[0]));
        mn.instructions.insert(store1, guard);
        return writeClass(cn);
    }

    // 5. FeatureUtil.isAreaSuitable: reuse one MutableBlockPos + single getBlockState per (dx, dy, dz)
    private static byte[] patchTfFeatureUtil(ClassNode cn) {
        String desc = "(L" + WG_LEVEL + ";L" + BLOCK_POS + ";IIIZ)Z";
        MethodNode mn = findMethod(cn, "isAreaSuitable", desc);
        precondition(mn != null, "FeatureUtil.isAreaSuitable missing");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        // Params: 0=level, 1=pos, 2=width, 3=height, 4=depth, 5=allowLiquid
        // Locals: 6=mpos, 7=px, 8=py, 9=pz, 10=dx, 11=dz, 12=below/s, 13=dy
        Object[] baseLocals = new Object[]{
            WG_LEVEL, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            MUTABLE_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
        };
        Object[] innerZLocals = new Object[]{
            WG_LEVEL, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            MUTABLE_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
        };
        Object[] innerYLocals = new Object[]{
            WG_LEVEL, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            MUTABLE_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            BLOCK_STATE, Opcodes.INTEGER
        };

        LabelNode lX = new LabelNode();
        LabelNode lZ = new LabelNode();
        LabelNode lBelowBad = new LabelNode();
        LabelNode lCheckAir = new LabelNode();
        LabelNode lY = new LabelNode();
        LabelNode lYOk = new LabelNode();
        LabelNode lNextZ = new LabelNode();
        LabelNode lDoneZ = new LabelNode();
        LabelNode lTrue = new LabelNode();

        InsnList il = mn.instructions;
        il.add(new TypeInsnNode(Opcodes.NEW, MUTABLE_POS));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MUTABLE_POS, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));

        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10)); // dx
        il.add(lX);
        il.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lTrue));

        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11)); // dz
        il.add(lZ);
        il.add(new FrameNode(Opcodes.F_FULL, innerZLocals.length, innerZLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDoneZ));

        // mpos.set(px + dx, py, pz + dz); if (!level.hasChunkAt(mpos)) return false;
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUTABLE_POS, "set", "(III)L" + MUTABLE_POS + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, WG_LEVEL, "hasChunkAt", "(L" + BLOCK_POS + ";)Z", true));
        LabelNode lHasChunk = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFNE, lHasChunk));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lHasChunk);
        il.add(new FrameNode(Opcodes.F_FULL, innerZLocals.length, innerZLocals, 0, new Object[0]));
        // mpos.set(px+dx, py-1, pz+dz); below = level.getBlockState(mpos)
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUTABLE_POS, "set", "(III)L" + MUTABLE_POS + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, WG_LEVEL, "getBlockState", "(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));

        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "isSolidRender", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lBelowBad));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "twilightforest/util/features/FeatureLogic", "isBlockNotOk", "(L" + BLOCK_STATE + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCheckAir));

        il.add(lBelowBad);
        il.add(new FrameNode(Opcodes.F_FULL, 13, new Object[]{
            WG_LEVEL, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            MUTABLE_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, BLOCK_STATE
        }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        LabelNode lRetFalse1 = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRetFalse1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "liquid", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lNextZ));
        il.add(lRetFalse1);
        il.add(new FrameNode(Opcodes.F_FULL, 13, new Object[]{
            WG_LEVEL, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            MUTABLE_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, BLOCK_STATE
        }, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lCheckAir);
        il.add(new FrameNode(Opcodes.F_FULL, 13, new Object[]{
            WG_LEVEL, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            MUTABLE_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, BLOCK_STATE
        }, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 13)); // dy
        il.add(lY);
        il.add(new FrameNode(Opcodes.F_FULL, innerYLocals.length, innerYLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lNextZ));

        // mpos.set(px+dx, py+dy, pz+dz); s = level.getBlockState(mpos) (single lookup!)
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUTABLE_POS, "set", "(III)L" + MUTABLE_POS + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, WG_LEVEL, "getBlockState", "(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));

        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "isAir", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lYOk));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "canBeReplaced", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lYOk));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        LabelNode lRetFalse2 = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRetFalse2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "liquid", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lYOk));
        il.add(lRetFalse2);
        il.add(new FrameNode(Opcodes.F_FULL, innerYLocals.length, innerYLocals, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lYOk);
        il.add(new FrameNode(Opcodes.F_FULL, innerYLocals.length, innerYLocals, 0, new Object[0]));
        il.add(new IincInsnNode(13, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lY));

        il.add(lNextZ);
        il.add(new FrameNode(Opcodes.F_FULL, innerZLocals.length, innerZLocals, 0, new Object[0]));
        il.add(new IincInsnNode(11, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lZ));

        il.add(lDoneZ);
        il.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 0, new Object[0]));
        il.add(new IincInsnNode(10, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lX));

        il.add(lTrue);
        il.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        return writeClass(cn);
    }

    // 6. UGClientRegistrationEvents.registerBlockColors: drop duplicate GLOOMGOURD_STEM & GLOOMGOURD_STEM_ATTACHED
    private static byte[] patchUgColors(ClassNode cn) {
        MethodNode mn = findMethod(cn, "registerBlockColors", null);
        precondition(mn != null, "UGClientRegistrationEvents.registerBlockColors missing");

        AbstractInsnNode arrSize = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isIntConst(n, 10) && nextReal(n) instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.ANEWARRAY && BLOCK.equals(ti.desc)) {
                arrSize = n;
                break;
            }
        }
        precondition(arrSize != null, "Expected Block[10] array in registerBlockColors");
        AbstractInsnNode cur = nextReal(nextReal(arrSize)); // capture BEFORE set() unlinks arrSize
        mn.instructions.set(arrSize, new IntInsnNode(Opcodes.BIPUSH, 8));

        // Walk the 10 DUP; <idx>; GETSTATIC <field>; INVOKEVIRTUAL; CHECKCAST; AASTORE elements
        // Remove elements 5 (GLOOMGOURD_STEM) and 6 (GLOOMGOURD_STEM_ATTACHED), shift 7->5, 8->6, 9->7
        int removed = 0;
        for (int i = 0; i < 10; i++) {
            precondition(cur != null && cur.getOpcode() == Opcodes.DUP, "Expected DUP for array slot " + i);
            AbstractInsnNode idxNode = nextReal(cur);
            AbstractInsnNode gfNode = nextReal(idxNode);
            AbstractInsnNode getNode = nextReal(gfNode);
            AbstractInsnNode castNode = nextReal(getNode);
            AbstractInsnNode storeNode = nextReal(castNode);
            precondition(gfNode instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC, "Expected GETSTATIC for slot " + i);
            precondition(storeNode != null && storeNode.getOpcode() == Opcodes.AASTORE, "Expected AASTORE for slot " + i);
            String fname = ((FieldInsnNode) gfNode).name;
            AbstractInsnNode after = nextReal(storeNode);

            if (i == 5 && "GLOOMGOURD_STEM".equals(fname) || i == 6 && "GLOOMGOURD_STEM_ATTACHED".equals(fname)) {
                mn.instructions.remove(cur);
                mn.instructions.remove(idxNode);
                mn.instructions.remove(gfNode);
                mn.instructions.remove(getNode);
                mn.instructions.remove(castNode);
                mn.instructions.remove(storeNode);
                removed++;
            } else if (i >= 7) {
                mn.instructions.set(idxNode, new IntInsnNode(Opcodes.BIPUSH, i - 2));
            }
            cur = after;
        }
        precondition(removed == 2, "Expected to remove 2 duplicate stem entries, removed " + removed);
        return writeClass(cn);
    }

    // 7. Undergarden ShardTorchBlock / ShardWallTorchBlock / CarvedGloomgourdShardBlock tick():
    //    Replace capturing lambda + list.forEach with zero-alloc indexed loop + single Vec3/DamageSource
    private static byte[] patchUgShardBlock(ClassNode cn) {
        MethodNode mn = findMethod(cn, "tick", null);
        precondition(mn != null, "Missing tick in " + cn.name);

        InvokeDynamicInsnNode acceptIdy = null;
        MethodInsnNode forEachCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InvokeDynamicInsnNode idy && "accept".equals(idy.name)) {
                acceptIdy = idy;
                AbstractInsnNode nx = nextReal(n);
                if (nx instanceof MethodInsnNode mi && LIST.equals(mi.owner) && "forEach".equals(mi.name)) {
                    forEachCall = mi;
                    break;
                }
            }
        }
        precondition(acceptIdy != null && forEachCall != null, "Missing list.forEach(lambda) in " + cn.name + ".tick");

        String helperDesc = "(L" + LIST + ";L" + SERVER_LEVEL + ";L" + BLOCK_POS + ";)V";
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$damageRotspawn",
            helperDesc,
            null, null
        );
        LabelNode lEmpty = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lDone = new LabelNode();

        // locals: 0=list, 1=level, 2=pos, 3=size, 4=center, 5=dmgSrc, 6=i, 7=entity
        InsnList hl = helper.instructions;
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 3));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hl.add(new JumpInsnNode(Opcodes.IFNE, lEmpty));
        hl.add(new InsnNode(Opcodes.RETURN));

        hl.add(lEmpty);
        hl.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{LIST, SERVER_LEVEL, BLOCK_POS, Opcodes.INTEGER}, 0, new Object[0]));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, VEC3, "atCenterOf", "(L" + VEC3I + ";)L" + VEC3 + ";", false));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 4));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "quek/undergarden/registry/UGDamageSources",
            "getShardTorchDamage", "(L" + LEVEL + ";L" + VEC3 + ";)L" + DAMAGE_SOURCE + ";", false));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 5));
        hl.add(new InsnNode(Opcodes.ICONST_0));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 6));

        Object[] loopLocals = new Object[]{LIST, SERVER_LEVEL, BLOCK_POS, Opcodes.INTEGER, VEC3, DAMAGE_SOURCE, Opcodes.INTEGER};
        hl.add(lLoop);
        hl.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 6));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 6));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
        hl.add(new TypeInsnNode(Opcodes.CHECKCAST, LIVING));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 7));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 7));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hl.add(new LdcInsnNode(4.0f));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING, "hurtServer",
            "(L" + SERVER_LEVEL + ";L" + DAMAGE_SOURCE + ";F)Z", false));
        hl.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 7));
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "quek/undergarden/block/ShardTorchBlock",
            "drawParticlesTo", "(L" + SERVER_LEVEL + ";L" + VEC3 + ";L" + ENTITY + ";)V", false));

        hl.add(lNext);
        hl.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
        hl.add(new IincInsnNode(6, 1));
        hl.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        hl.add(lDone);
        hl.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
        hl.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(helper);

        // Stack before acceptIdy is [list, serverLevel, blockPos]
        mn.instructions.insertBefore(acceptIdy, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$damageRotspawn", helperDesc, false));
        mn.instructions.remove(acceptIdy);
        mn.instructions.remove(forEachCall);
        return writeClass(cn);
    }

    // 8. deeperdarker VibrationListenerMixin.handleGameEvent: insert RETURN after every setReturnValue(false)
    private static byte[] patchDdVibration(ClassNode cn) {
        MethodNode mn = findMethod(cn, "handleGameEvent", null);
        precondition(mn != null, "VibrationListenerMixin.handleGameEvent missing");
        int inserted = 0;
        List<MethodInsnNode> targets = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && CIR.equals(mi.owner) && "setReturnValue".equals(mi.name)) {
                AbstractInsnNode nx = nextReal(n);
                if (nx == null || nx.getOpcode() != Opcodes.RETURN) {
                    targets.add(mi);
                }
            }
        }
        precondition(!targets.isEmpty(), "Expected at least 1 setReturnValue without early return");
        for (MethodInsnNode mi : targets) {
            mn.instructions.insert(mi, new InsnNode(Opcodes.RETURN));
            inserted++;
        }
        // Double-check CheckClassAdapter output only for errors
        // Note: verifyClass checks sw.length() > 0 above; use F_NEW on all expanded frames.
        return writeClass(cn);
    }
}
"""


def _set_stream_true_for_entry(entry: Any) -> tuple[Any, bool]:
    if isinstance(entry, str):
        return {"name": entry, "stream": True}, True
    if isinstance(entry, dict):
        if entry.get("type") == "event":
            return entry, False
        if entry.get("stream") is True:
            return entry, False
        updated = dict(entry)
        updated["stream"] = True
        return updated, True
    return entry, False


def _patch_sounds_json(raw: bytes, ns: str, event_names: tuple[str, ...], ogg_sizes: dict[str, int] | None = None, min_bytes: int = 0) -> tuple[bytes, int]:
    data = json.loads(raw.decode("utf-8"))
    changed = 0
    for ev in event_names:
        body = data.get(ev)
        if not isinstance(body, dict):
            continue
        sounds = body.get("sounds")
        if not isinstance(sounds, list):
            continue
        new_sounds = []
        for entry in sounds:
            name = entry if isinstance(entry, str) else (entry.get("name", "") if isinstance(entry, dict) else "")
            if ogg_sizes is not None and min_bytes > 0 and isinstance(name, str):
                sns, spath = name.split(":", 1) if ":" in name else (ns, name)
                sz = ogg_sizes.get(f"assets/{sns}/sounds/{spath}.ogg", 0)
                if sz < min_bytes:
                    new_sounds.append(entry)
                    continue
            updated, did = _set_stream_true_for_entry(entry)
            if did:
                changed += 1
            new_sounds.append(updated)
        body["sounds"] = new_sounds
    if changed == 0:
        return raw, 0
    out = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    return out, changed


def _downscale_png(raw: bytes, max_width: int) -> tuple[bytes, bool]:
    if Image is None:
        raise RuntimeError("Pillow is required to downscale deeperdarker banner.png")
    with Image.open(io.BytesIO(raw)) as img:
        if img.width <= max_width:
            return raw, False
        new_h = max(1, round(img.height * (max_width / img.width)))
        resized = img.convert("RGBA").resize((max_width, new_h), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        resized.save(buf, format="PNG", optimize=True)
        return buf.getvalue(), True


def _compile_asm_helper(work_dir: Path, asm_cp: str) -> Path:
    javac_exe, _ = find_java_tools()
    src = work_dir / "PatchOptDimensionsA.java"
    src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
    r = subprocess.run(
        [javac_exe, "-cp", asm_cp, "-d", str(work_dir), str(src)],
        capture_output=True, text=True, errors="replace",
    )
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stdout}\n{r.stderr}")
    return work_dir


def _run_asm_helper(java_exe: str, asm_cp: str, helper_dir: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    cp = f"{helper_dir}{os.pathsep}{asm_cp}"
    return subprocess.run(
        [java_exe, "-cp", cp, "PatchOptDimensionsA", *args],
        capture_output=True, text=True, errors="replace",
    )


def _rewrite_jar(jar_path: Path, replacements: dict[str, bytes], deletions: set[str]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    fn = info.filename
                    if fn in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {fn}")
                    seen.add(fn)
                    if fn in deletions:
                        continue
                    data = replacements.get(fn)
                    if data is None:
                        data = zin.read(fn)
                    out_info = zipfile.ZipInfo(fn, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = info.extra
                    out_info.compress_type = zipfile.ZIP_STORED if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
            bad = zchk.testzip()
            if bad is not None:
                raise ValueError(f"Corrupt ZIP entry in {jar_path.name}: {bad}")
        for attempt in range(8):
            try:
                os.replace(tmp_path, jar_path)
                return
            except PermissionError:
                if attempt == 7:
                    raise
                time.sleep(0.5)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def _process_jar(
    jar_path: Path,
    mode: str,
    java_exe: str,
    asm_cp: str,
    helper_dir: Path,
    work_dir: Path,
) -> tuple[bool, list[str]]:
    jn = jar_path.name
    pending: list[str] = []
    replacements: dict[str, bytes] = {}
    deletions: set[str] = set()

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        ogg_sizes = {i.filename: i.file_size for i in zf.infolist() if i.filename.endswith(".ogg")}

        # 1. Asset / JSON rules per jar
        if jn == AETHER_JAR:
            for d in AETHER_DELETE:
                if d in names:
                    pending.append(f"del:{d}")
                    deletions.add(d)
            sj_path = "assets/aether/sounds.json"
            new_sj, cnt = _patch_sounds_json(zf.read(sj_path), "aether", ("block.aether_portal.travel",))
            if cnt:
                pending.append(f"sounds:{sj_path}(+{cnt} stream)")
                replacements[sj_path] = new_sj

        elif jn == TF_JAR:
            for d in TF_DELETE:
                if d in names:
                    pending.append(f"del:{d}")
                    deletions.add(d)
            sj_path = "assets/twilightforest/sounds.json"
            new_sj, cnt = _patch_sounds_json(zf.read(sj_path), "twilightforest", ("block.twilightforest.beanstalk.grow",))
            if cnt:
                pending.append(f"sounds:{sj_path}(+{cnt} stream)")
                replacements[sj_path] = new_sj

        elif jn == UG_JAR:
            sj_path = "assets/undergarden/sounds.json"
            new_sj, cnt = _patch_sounds_json(
                zf.read(sj_path), "undergarden", UG_STREAM_EVENTS,
                ogg_sizes=ogg_sizes, min_bytes=UG_STREAM_MIN_BYTES,
            )
            if cnt:
                pending.append(f"sounds:{sj_path}(+{cnt} stream)")
                replacements[sj_path] = new_sj

        elif jn == DD_JAR:
            for n in sorted(names):
                if n.startswith(".cache/"):
                    pending.append(f"del:{n}")
                    deletions.add(n)
            if "banner.png" in names:
                raw_banner = zf.read("banner.png")
                if mode == "check":
                    if Image is None:
                        raise RuntimeError("Pillow is required to inspect banner.png")
                    with Image.open(io.BytesIO(raw_banner)) as img:
                        if img.width > DD_BANNER_MAX_WIDTH:
                            pending.append(f"banner:banner.png({img.width}x{img.height}->512w)")
                else:
                    new_b, did = _downscale_png(raw_banner, DD_BANNER_MAX_WIDTH)
                    if did:
                        pending.append("banner:banner.png(->512w)")
                        replacements["banner.png"] = new_b
            sj_path = "assets/deeperdarker/sounds.json"
            new_sj, cnt = _patch_sounds_json(zf.read(sj_path), "deeperdarker", ("ambient.otherside.additions",))
            if cnt:
                pending.append(f"sounds:{sj_path}(+{cnt} stream)")
                replacements[sj_path] = new_sj

        # 2. ASM bytecode specs
        for spec, entry in CLASS_SPECS[jn]:
            if entry not in names:
                print(f"PRECONDITION_MISMATCH: Missing class {entry} in {jn}", file=sys.stderr)
                sys.exit(2)
            in_cls = work_dir / f"{spec}_in.class"
            out_cls = work_dir / f"{spec}_out.class"
            in_cls.write_bytes(zf.read(entry))
            chk = _run_asm_helper(java_exe, asm_cp, helper_dir, ["check", spec, str(in_cls)])
            if chk.returncode == 2:
                print(chk.stderr.strip(), file=sys.stderr)
                sys.exit(2)
            if chk.returncode != 0:
                raise RuntimeError(f"ASM check failed for {spec}: {chk.stdout} {chk.stderr}")
            state = chk.stdout.strip()
            if state == "UNPATCHED":
                pending.append(f"asm:{spec}")
                if mode == "apply":
                    ap = _run_asm_helper(java_exe, asm_cp, helper_dir, ["apply", spec, str(in_cls), str(out_cls)])
                    if ap.returncode == 2:
                        print(ap.stderr.strip(), file=sys.stderr)
                        sys.exit(2)
                    if ap.returncode != 0:
                        raise RuntimeError(f"ASM apply failed for {spec}: {ap.stdout} {ap.stderr}")
                    replacements[entry] = out_cls.read_bytes()

    if mode == "apply" and (replacements or deletions):
        _rewrite_jar(jar_path, replacements, deletions)
        verify_zip_integrity(jar_path)
    return bool(pending), pending


def main() -> int:
    parser = argparse.ArgumentParser(description="Optimize Aether, TwilightForest, Undergarden, and deeperdarker (MC 26.4).")
    mx = parser.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true", help="Check whether all patches are applied.")
    mx.add_argument("--apply", action="store_true", help="Apply patches atomically.")
    parser.add_argument("--mods", required=True, type=Path, help="Directory containing the target mod jars.")
    parser.add_argument("--asm-dir", default=None, type=Path, help="Optional OW2 ASM 9.x jars directory.")
    args = parser.parse_args()

    mode = "check" if args.check else "apply"
    mods_dir: Path = args.mods
    if not mods_dir.is_dir():
        print(f"ERROR: --mods directory does not exist: {mods_dir}", file=sys.stderr)
        return 1

    asm_jars = find_asm_jars(args.asm_dir)
    asm_cp = os.pathsep.join(str(j) for j in asm_jars)
    _, java_exe = find_java_tools()

    missing = [j for j in ALL_JARS if not (mods_dir / j).is_file()]
    if missing:
        print(f"ERROR: Missing target jar(s) in {mods_dir}: {missing}", file=sys.stderr)
        return 1

    any_pending = False
    with tempfile.TemporaryDirectory(prefix="opt_dims_a_") as td:
        work_dir = Path(td)
        helper_dir = _compile_asm_helper(work_dir, asm_cp)
        for jn in ALL_JARS:
            jp = mods_dir / jn
            before_sz = jp.stat().st_size
            had_pending, items = _process_jar(jp, mode, java_exe, asm_cp, helper_dir, work_dir)
            if had_pending:
                any_pending = True
            if mode == "apply":
                after_sz = jp.stat().st_size
                sha = sha256_file(jp)
                delta = after_sz - before_sz
                status = f"PATCHED ({len(items)} ops, delta={delta:+d} B)" if had_pending else "ALREADY_PATCHED"
                print(f"[{status}] {jn}: size={after_sz} B sha256={sha}")
                if had_pending:
                    for it in items:
                        print(f"  - {it}")
            else:
                status = f"UNPATCHED ({len(items)} pending)" if had_pending else "PATCHED"
                print(f"[{status}] {jn}")
                for it in items:
                    print(f"  - {it}")

    if mode == "check" and any_pending:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
