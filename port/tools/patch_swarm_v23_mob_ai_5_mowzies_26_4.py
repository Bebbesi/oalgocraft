#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Mowzie's Mobs 1.8.2 (Mob AI / Tick Audit, #3584).

Fixes:
  1. server/ai/ElokosaLeapGoal:
     - Replaces the 115,169-block `BlockPos.betweenClosedStream` + 6x `PossibleJump` allocation bomb
       with a tight, zero-stream `MutableBlockPos` scan that checks `level.hasChunk(x >> 4, z >> 4)`
       once per column (never triggers unloaded chunk loads), reads `getBlockState` once per block,
       validates `!adj.isSolid()` BEFORE allocating `immutable()` / `PossibleJump`, and maintains a
       bounded top-128 highest-scoring candidate list.
     - Adds a scan cooldown (`oalgo$genCooldownTicks`: 40 ticks on empty, 20 ticks after scan) so
       `StalkingLeapGoal.ignoreTimerCondition() == true` can never trigger full scans every tick.
  2. server/entity/elokosa/EntityElokosa:
     - Fixes `checkForClingInDirection(Vec3)` calling `blockCollisions.iterator()` on every loop
       iteration (which repeatedly inspected the exact same first collision shape 8 times instead
       of iterating through up to 8 distinct collision shapes).
  3. server/entity/elokosa/EntityElokosaFollower & server/entity/umvuthana/EntityUmvuthanaFollower:
     - Caches `this.leader` lookups in `getLeader()` when `this.leader != null && !isRemoved() &&
       sameLevel && within33Blocks && uuidMatches`, turning every-tick `hasHome()`,
       `getHomePosition()`, `WanderLeapGoal.scoreJump()`, and `UmvuthanaFollowerToPlayer.tick()`
       from repeated 64x64x64 `getEntitiesOfClass` scans into O(1) zero-allocation checks.
     - Rate-limits fallback `getEntitiesOfClass` scans when `this.leader == null` to once every
       20 ticks (caching the result for same-tick callers) and caches parsed `UUID` to avoid
       repeated `UUID.fromString(String)` calls. Does NOT mutate `this.leader`, preserving
       `addAsPackMember()` in `tick()`.
  4. server/entity/bluff/EntityBluff$BluffNoPathGoal:
     - Throttles synchronous A* `groundNav.createPath(target, 0)` in `canUse()` and
       `canContinueToUse()` to once every 10 ticks per target instead of every single tick.
  5. server/entity/bluff/EntityBluff$BluffAttackAbility:
     - Guards `prevTargetPos == null` in `shootFissureAtTarget` to prevent NPE when `start()` ran
       before a target was acquired.
  6. server/ServerEventHandler:
     - Early-returns in `onSpawnPlacementCheck` BEFORE `getLevel()` / `structureManager()` /
       `registryAccess()` / `lookupOrThrow()` / `ResourceKey.create()` when entity category is not
       `MobCategory.MONSTER`, and caches the Monastery `ResourceKey<Structure>` statically.

Uses OW2 ASM 9.x `ClassReader.EXPAND_FRAMES` + `ClassWriter.COMPUTE_MAXS` (no automatic frame recomputation),
explicit `F_NEW` `FrameNode`s, `CheckClassAdapter`, `BasicVerifier`, and real JVM `java -Xverify:all`.
Preserves `ZIP_STORED` + timestamps + metadata on unmodified entries.

Usage:
    python port/tools/patch_swarm_v23_mob_ai_5_mowzies_26_4.py --check [jar]
    python port/tools/patch_swarm_v23_mob_ai_5_mowzies_26_4.py --apply [jar]
    python port/tools/patch_swarm_v23_mob_ai_5_mowzies_26_4.py --self-test [jar]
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

from jar_tools import atomic_replace, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_release_staging\v1.0.15\mods\mowziesmobs-26.4-1.8.2.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

TARGET_CLASSES = (
    "com/bobmowzie/mowziesmobs/server/ai/ElokosaLeapGoal.class",
    "com/bobmowzie/mowziesmobs/server/entity/elokosa/EntityElokosa.class",
    "com/bobmowzie/mowziesmobs/server/entity/elokosa/EntityElokosaFollower.class",
    "com/bobmowzie/mowziesmobs/server/entity/umvuthana/EntityUmvuthanaFollower.class",
    "com/bobmowzie/mowziesmobs/server/entity/bluff/EntityBluff$BluffNoPathGoal.class",
    "com/bobmowzie/mowziesmobs/server/entity/bluff/EntityBluff$BluffAttackAbility.class",
    "com/bobmowzie/mowziesmobs/server/ServerEventHandler.class",
)

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchMowziesMobAi5 {
    private static final String LEAP = "com/bobmowzie/mowziesmobs/server/ai/ElokosaLeapGoal";
    private static final String JUMP = "com/bobmowzie/mowziesmobs/server/ai/ElokosaLeapGoal$PossibleJump";
    private static final String ELOKOSA = "com/bobmowzie/mowziesmobs/server/entity/elokosa/EntityElokosa";
    private static final String E_FOLLOWER = "com/bobmowzie/mowziesmobs/server/entity/elokosa/EntityElokosaFollower";
    private static final String U_FOLLOWER = "com/bobmowzie/mowziesmobs/server/entity/umvuthana/EntityUmvuthanaFollower";
    private static final String BLUFF = "com/bobmowzie/mowziesmobs/server/entity/bluff/EntityBluff";
    private static final String BLUFF_NOPATH = "com/bobmowzie/mowziesmobs/server/entity/bluff/EntityBluff$BluffNoPathGoal";
    private static final String BLUFF_ATK = "com/bobmowzie/mowziesmobs/server/entity/bluff/EntityBluff$BluffAttackAbility";
    private static final String SEH = "com/bobmowzie/mowziesmobs/server/ServerEventHandler";
    private static final String STRUCT_TYPES = "com/bobmowzie/mowziesmobs/server/world/feature/structure/StructureTypeHandler";

    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String LEVEL_READER = "net/minecraft/world/level/LevelReader";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String MUT_POS = "net/minecraft/core/BlockPos$MutableBlockPos";
    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String DIR = "net/minecraft/core/Direction";
    private static final String ENTITY = "net/minecraft/world/entity/Entity";
    private static final String LIVING = "net/minecraft/world/entity/LivingEntity";
    private static final String ENTITY_TYPE = "net/minecraft/world/entity/EntityType";
    private static final String MOB_CAT = "net/minecraft/world/entity/MobCategory";
    private static final String VEC3 = "net/minecraft/world/phys/Vec3";
    private static final String AABB = "net/minecraft/world/phys/AABB";
    private static final String SYNCH = "net/minecraft/network/syncher/SynchedEntityData";
    private static final String DATA_ACC = "net/minecraft/network/syncher/EntityDataAccessor";
    private static final String SPAWN_EVT = "net/neoforged/neoforge/event/entity/living/MobSpawnEvent$SpawnPlacementCheck";
    private static final String RES_KEY = "net/minecraft/resources/ResourceKey";
    private static final String REGISTRIES = "net/minecraft/core/registries/Registries";
    private static final String DEF_HOLDER = "net/neoforged/neoforge/registries/DeferredHolder";
    private static final String ID = "net/minecraft/resources/Identifier";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        Files.createDirectories(outDir);

        boolean allPatched = true;
        boolean anyPatched = false;

        String[] rels = {
            LEAP + ".class",
            ELOKOSA + ".class",
            E_FOLLOWER + ".class",
            U_FOLLOWER + ".class",
            BLUFF_NOPATH + ".class",
            BLUFF_ATK + ".class",
            SEH + ".class"
        };

        for (String rel : rels) {
            ClassNode cn = readClass(inDir.resolve(rel));
            boolean isPatched;
            switch (cn.name) {
                case LEAP: isPatched = hasField(cn, "oalgo$genCooldownTicks"); break;
                case ELOKOSA: isPatched = isClingIteratorFixed(cn); break;
                case E_FOLLOWER:
                case U_FOLLOWER: isPatched = hasField(cn, "oalgo$nextLeaderScanTick"); break;
                case BLUFF_NOPATH: isPatched = hasField(cn, "oalgo$nextPathCheckTick"); break;
                case BLUFF_ATK: isPatched = isBluffPrevTargetGuarded(cn); break;
                case SEH: isPatched = hasField(cn, "oalgo$monasteryKey"); break;
                default: throw new IllegalStateException("Unexpected class: " + cn.name);
            }
            if (isPatched) anyPatched = true; else allPatched = false;

            if ("patch".equals(mode)) {
                boolean changed = false;
                if (!isPatched) {
                    switch (cn.name) {
                        case LEAP: patchElokosaLeapGoal(cn); break;
                        case ELOKOSA: patchEntityElokosaCling(cn); break;
                        case E_FOLLOWER:
                        case U_FOLLOWER: patchFollowerGetLeader(cn); break;
                        case BLUFF_NOPATH: patchBluffNoPathGoal(cn); break;
                        case BLUFF_ATK: patchBluffAttackAbility(cn); break;
                        case SEH: patchServerEventHandler(cn); break;
                    }
                    changed = true;
                }
                byte[] outBytes = writeAndVerify(cn);
                if (changed) {
                    Path target = outDir.resolve(rel);
                    Files.createDirectories(target.getParent());
                    Files.write(target, outBytes);
                }
            }
        }

        if ("check".equals(mode)) {
            if (allPatched) {
                System.out.println("CHECK=PATCHED");
                System.exit(0);
            } else if (!anyPatched) {
                System.out.println("CHECK=UNPATCHED");
                System.exit(1);
            } else {
                System.out.println("CHECK=PARTIAL");
                System.exit(1);
            }
        } else {
            System.out.println(allPatched ? "APPLY=ALREADY_PATCHED" : "APPLY=PATCHED");
        }
    }

    private static ClassNode readClass(Path p) throws IOException {
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(Files.readAllBytes(p)).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();

        CheckClassAdapter cca = new CheckClassAdapter(new ClassVisitor(Opcodes.ASM9) {}, false);
        new ClassReader(bytes).accept(cca, 0);

        ClassNode checkNode = new ClassNode(Opcodes.ASM9);
        new ClassReader(bytes).accept(checkNode, ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : checkNode.methods) {
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(checkNode.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException("BasicVerifier failed on " + checkNode.name + "." + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
        return bytes;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Method not found: " + cn.name + "." + name + desc);
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode node) {
        AbstractInsnNode cur = node != null ? node.getPrevious() : null;
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    private static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    private static boolean isClingIteratorFixed(ClassNode cn) {
        MethodNode mn = findMethod(cn, "checkForClingInDirection", "(L" + VEC3 + ";)Z");
        int iterCalls = 0;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode min && min.name.equals("iterator") && min.owner.equals("java/lang/Iterable")) {
                iterCalls++;
            }
        }
        return iterCalls == 1;
    }

    private static boolean isBluffPrevTargetGuarded(ClassNode cn) {
        MethodNode mn = findMethod(cn, "shootFissureAtTarget", "(L" + LIVING + ";L" + VEC3 + ";F)V");
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode min && min.name.equals("oalgo$ensurePrevPos")) {
                return true;
            }
        }
        return false;
    }

    // 1. ElokosaLeapGoal: bounded top-128 zero-stream MutableBlockPos scan + hasChunk column guard + cooldown
    private static void patchElokosaLeapGoal(ClassNode cn) {
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$genCooldownTicks", "I", null, null));

        // Helper: private static void oalgo$tryAdd(ArrayList list, BlockPos.MutableBlockPos pos, Direction dir, int score)
        MethodNode tryAdd = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$tryAdd",
            "(Ljava/util/ArrayList;L" + MUT_POS + ";L" + DIR + ";I)V",
            null,
            null
        );
        {
            InsnList il = tryAdd.instructions;
            LabelNode lAdd = new LabelNode();
            LabelNode lScan = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lAfterScan = new LabelNode();
            LabelNode lDone = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 128));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lAdd));

            // Find lowest-scoring entry in list (size == 128)
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4)); // minIdx
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, JUMP));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JUMP, "getWeight", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5)); // minWeight
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6)); // i
            Object[] scanLocals = new Object[]{"java/util/ArrayList", MUT_POS, DIR, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
            il.add(lScan);
            il.add(fNew(scanLocals, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lAfterScan));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, JUMP));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JUMP, "getWeight", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7)); // w
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lNext));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(lNext);
            il.add(fNew(scanLocals, new Object[]{}));
            il.add(new IincInsnNode(6, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lScan));

            il.add(lAfterScan);
            il.add(fNew(new Object[]{"java/util/ArrayList", MUT_POS, DIR, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new TypeInsnNode(Opcodes.NEW, JUMP));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "immutable", "()L" + BLOCK_POS + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, JUMP, "<init>", "(L" + BLOCK_POS + ";L" + DIR + ";I)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "set", "(ILjava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lAdd);
            il.add(fNew(new Object[]{"java/util/ArrayList", MUT_POS, DIR, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.NEW, JUMP));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "immutable", "()L" + BLOCK_POS + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, JUMP, "<init>", "(L" + BLOCK_POS + ";L" + DIR + ";I)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(Opcodes.POP));

            il.add(lDone);
            il.add(fNew(new Object[]{"java/util/ArrayList", MUT_POS, DIR, Opcodes.INTEGER}, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
        }
        cn.methods.add(tryAdd);

        // Replace generateCandidates()V
        MethodNode gen = findMethod(cn, "generateCandidates", "()V");
        gen.instructions.clear();
        gen.tryCatchBlocks.clear();
        gen.localVariables = null;
        {
            InsnList il = gen.instructions;
            LabelNode lLoopX = new LabelNode();
            LabelNode lLoopZ = new LabelNode();
            LabelNode lLoopY = new LabelNode();
            LabelNode lNextY = new LabelNode();
            LabelNode lNextZ = new LabelNode();
            LabelNode lNextX = new LabelNode();
            LabelNode lEnd = new LabelNode();
            LabelNode lCheckAdj = new LabelNode();
            LabelNode lNotLadder = new LabelNode();
            LabelNode lNotLadderDone = new LabelNode();
            LabelNode lSolidOk = new LabelNode();
            LabelNode lAfterDown = new LabelNode();
            LabelNode lAfterNorth = new LabelNode();
            LabelNode lAfterSouth = new LabelNode();
            LabelNode lAfterEast = new LabelNode();
            LabelNode lAfterWest = new LabelNode();

            // 1: origin, 2: ox, 3: oy, 4: oz, 5: yCenter, 6: level, 7: list, 8: pos, 9: adj
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, LEAP, "elokosa", "L" + ELOKOSA + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "blockPosition", "()L" + BLOCK_POS + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 6));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, LEAP, "elokosa", "L" + ELOKOSA + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "level", "()L" + LEVEL + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 128));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new TypeInsnNode(Opcodes.NEW, MUT_POS));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MUT_POS, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new TypeInsnNode(Opcodes.NEW, MUT_POS));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MUT_POS, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));

            // 10: x, 11: dx, 12: dx2, 13: z, 14: dz, 15: dxz2, 16: y, 17: dy
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 26));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new VarInsnNode(Opcodes.ISTORE, 10));

            Object[] locX = new Object[]{
                LEAP, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                LEVEL, "java/util/ArrayList", MUT_POS, MUT_POS, Opcodes.INTEGER
            };
            il.add(lLoopX);
            il.add(fNew(locX, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 26));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lEnd));

            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new VarInsnNode(Opcodes.ISTORE, 11));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new InsnNode(Opcodes.IMUL));
            il.add(new VarInsnNode(Opcodes.ISTORE, 12));

            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 26));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new VarInsnNode(Opcodes.ISTORE, 13));

            Object[] locZ = new Object[]{
                LEAP, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                LEVEL, "java/util/ArrayList", MUT_POS, MUT_POS,
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
            };
            il.add(lLoopZ);
            il.add(fNew(locZ, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 13));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 26));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lNextX));

            il.add(new VarInsnNode(Opcodes.ILOAD, 13));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new VarInsnNode(Opcodes.ISTORE, 14));
            il.add(new VarInsnNode(Opcodes.ILOAD, 12));
            il.add(new VarInsnNode(Opcodes.ILOAD, 14));
            il.add(new VarInsnNode(Opcodes.ILOAD, 14));
            il.add(new InsnNode(Opcodes.IMUL));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new VarInsnNode(Opcodes.ISTORE, 15));
            il.add(new VarInsnNode(Opcodes.ILOAD, 15));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 676));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lNextZ));

            // Column chunk-loaded check: if (!level.hasChunk(x >> 4, z >> 4)) continue;
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new InsnNode(Opcodes.ISHR));
            il.add(new VarInsnNode(Opcodes.ILOAD, 13));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new InsnNode(Opcodes.ISHR));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LEVEL_READER, "hasChunk", "(II)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNextZ));

            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 20));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new VarInsnNode(Opcodes.ISTORE, 16));

            Object[] locY = new Object[]{
                LEAP, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                LEVEL, "java/util/ArrayList", MUT_POS, MUT_POS,
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
            };
            il.add(lLoopY);
            il.add(fNew(locY, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 16));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 20));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lNextZ));

            // dy = y - oy; check dxz2 + dy*dy <= 676
            il.add(new VarInsnNode(Opcodes.ILOAD, 16));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new VarInsnNode(Opcodes.ISTORE, 17));
            il.add(new VarInsnNode(Opcodes.ILOAD, 15));
            il.add(new VarInsnNode(Opcodes.ILOAD, 17));
            il.add(new VarInsnNode(Opcodes.ILOAD, 17));
            il.add(new InsnNode(Opcodes.IMUL));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNextY)); // skip origin (dx=dy=dz=0)
            il.add(new VarInsnNode(Opcodes.ILOAD, 15));
            il.add(new VarInsnNode(Opcodes.ILOAD, 17));
            il.add(new VarInsnNode(Opcodes.ILOAD, 17));
            il.add(new InsnNode(Opcodes.IMUL));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 676));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lNextY));

            // pos.set(x, y, z); BlockState state = level.getBlockState(pos);
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new VarInsnNode(Opcodes.ILOAD, 16));
            il.add(new VarInsnNode(Opcodes.ILOAD, 13));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUT_POS, "set", "(III)L" + MUT_POS + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockState", "(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 18)); // state

            // boolean ladder = state.isLadder(level, pos, this.elokosa);
            il.add(new VarInsnNode(Opcodes.ALOAD, 18));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, LEAP, "elokosa", "L" + ELOKOSA + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "isLadder",
                "(L" + LEVEL_READER + ";L" + BLOCK_POS + ";L" + LIVING + ";)Z", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 19)); // ladder
            il.add(new VarInsnNode(Opcodes.ILOAD, 19));
            il.add(new JumpInsnNode(Opcodes.IFNE, lSolidOk));
            il.add(new VarInsnNode(Opcodes.ALOAD, 18));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "isSolid", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNextY));

            Object[] locHit = new Object[]{
                LEAP, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                LEVEL, "java/util/ArrayList", MUT_POS, MUT_POS,
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                BLOCK_STATE, Opcodes.INTEGER
            };
            il.add(lSolidOk);
            il.add(fNew(locHit, new Object[]{}));

            // Always check UP face
            emitFaceCheck(il, "UP", 0, 1, 0, lCheckAdj);
            il.add(lCheckAdj);
            il.add(fNew(locHit, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 19));
            il.add(new JumpInsnNode(Opcodes.IFNE, lNextY)); // ladder only emits UP

            // Non-ladder: check DOWN, NORTH(0,0,-1), SOUTH(0,0,1), EAST(1,0,0), WEST(-1,0,0)
            emitFaceCheck(il, "DOWN", 0, -1, 0, lAfterDown);
            il.add(lAfterDown);
            il.add(fNew(locHit, new Object[]{}));
            emitFaceCheck(il, "NORTH", 0, 0, -1, lAfterNorth);
            il.add(lAfterNorth);
            il.add(fNew(locHit, new Object[]{}));
            emitFaceCheck(il, "SOUTH", 0, 0, 1, lAfterSouth);
            il.add(lAfterSouth);
            il.add(fNew(locHit, new Object[]{}));
            emitFaceCheck(il, "EAST", 1, 0, 0, lAfterEast);
            il.add(lAfterEast);
            il.add(fNew(locHit, new Object[]{}));
            emitFaceCheck(il, "WEST", -1, 0, 0, lNextY);

            il.add(lNextY);
            il.add(fNew(locY, new Object[]{}));
            il.add(new IincInsnNode(16, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoopY));

            il.add(lNextZ);
            il.add(fNew(locZ, new Object[]{}));
            il.add(new IincInsnNode(13, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoopZ));

            il.add(lNextX);
            il.add(fNew(locX, new Object[]{}));
            il.add(new IincInsnNode(10, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoopX));

            il.add(lEnd);
            il.add(fNew(locX, new Object[]{}));
            // Sort descending by weight: list.sort(Comparator.comparingInt(p -> -p.getWeight()))
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new InvokeDynamicInsnNode(
                "applyAsInt",
                "()Ljava/util/function/ToIntFunction;",
                new Handle(Opcodes.H_INVOKESTATIC, "java/lang/invoke/LambdaMetafactory", "metafactory",
                    "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;",
                    false),
                Type.getType("(Ljava/lang/Object;)I"),
                new Handle(Opcodes.H_INVOKESTATIC, LEAP, "lambda$generateCandidates$3", "(L" + JUMP + ";)I", false),
                Type.getType("(L" + JUMP + ";)I")
            ));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Comparator", "comparingInt",
                "(Ljava/util/function/ToIntFunction;)Ljava/util/Comparator;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "sort", "(Ljava/util/Comparator;)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, LEAP, "jumpCandidates", "Ljava/util/List;"));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        // Wrap canUse() to apply scan cooldown when jumpCandidates is empty
        MethodNode origCanUse = findMethod(cn, "canUse", "()Z");
        // Insert cooldown check right before INVOKEVIRTUAL ElokosaLeapGoal.generateCandidates()V
        AbstractInsnNode genCall = null;
        for (AbstractInsnNode insn : origCanUse.instructions) {
            if (insn instanceof MethodInsnNode min && min.name.equals("generateCandidates") && min.owner.equals(LEAP)) {
                genCall = insn;
                break;
            }
        }
        if (genCall == null) {
            throw new IllegalStateException("generateCandidates() call not found in ElokosaLeapGoal.canUse");
        }
        // Replace `aload_0; invokevirtual generateCandidates()` with `aload_0; invokevirtual oalgo$guardedGenerateCandidates()Z; ifeq lRetFalse`
        origCanUse.name = "oalgo$origCanUse";
        origCanUse.access = Opcodes.ACC_PRIVATE;
        MethodNode guardedGen = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$guardedGenerateCandidates", "()Z", null, null);
        {
            InsnList il = guardedGen.instructions;
            LabelNode lRun = new LabelNode();
            LabelNode lNonEmpty = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, LEAP, "oalgo$genCooldownTicks", "I"));
            il.add(new JumpInsnNode(Opcodes.IFLE, lRun));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, LEAP, "oalgo$genCooldownTicks", "I"));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, LEAP, "oalgo$genCooldownTicks", "I"));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lRun);
            il.add(fNew(new Object[]{LEAP}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEAP, "generateCandidates", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, LEAP, "jumpCandidates", "Ljava/util/List;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNonEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 40));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, LEAP, "oalgo$genCooldownTicks", "I"));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lNonEmpty);
            il.add(fNew(new Object[]{LEAP}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 20));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, LEAP, "oalgo$genCooldownTicks", "I"));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
        }
        cn.methods.add(guardedGen);

        // Emit clean public canUse() that decrements cooldown when empty, otherwise delegates to oalgo$origCanUse
        MethodNode canUse = new MethodNode(Opcodes.ACC_PUBLIC, "canUse", "()Z", null, null);
        {
            InsnList il = canUse.instructions;
            LabelNode lFalse = new LabelNode();
            LabelNode lCall = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, LEAP, "jumpCandidates", "Ljava/util/List;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lCall));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, LEAP, "oalgo$genCooldownTicks", "I"));
            il.add(new JumpInsnNode(Opcodes.IFLE, lCall));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, LEAP, "oalgo$genCooldownTicks", "I"));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, LEAP, "oalgo$genCooldownTicks", "I"));
            il.add(lFalse);
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lCall);
            il.add(fNew(new Object[]{LEAP}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEAP, "oalgo$origCanUse", "()Z", false));
            il.add(new InsnNode(Opcodes.IRETURN));
        }
        // Also set cooldown inside oalgo$origCanUse right after generateCandidates() by redirecting to oalgo$guardedGenerateCandidates
        for (AbstractInsnNode insn = origCanUse.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min && min.name.equals("generateCandidates") && min.owner.equals(LEAP)) {
                min.name = "oalgo$guardedGenerateCandidates";
                min.desc = "()Z";
                origCanUse.instructions.insert(min, new InsnNode(Opcodes.POP));
                break;
            }
        }
        cn.methods.add(canUse);
    }

    private static void emitFaceCheck(InsnList il, String dirField, int ox, int oy, int oz, LabelNode skipLabel) {
        // adj.set(x + ox, y + oy, z + oz);
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        if (ox == 1) { il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD)); }
        else if (ox == -1) { il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.ISUB)); }
        il.add(new VarInsnNode(Opcodes.ILOAD, 16));
        if (oy == 1) { il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD)); }
        else if (oy == -1) { il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.ISUB)); }
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        if (oz == 1) { il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD)); }
        else if (oz == -1) { il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.ISUB)); }
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUT_POS, "set", "(III)L" + MUT_POS + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        // if (!level.getBlockState(adj).isSolid()) oalgo$tryAdd(list, pos, Direction.<dirField>, scoreJump(pos, Direction.<dirField>));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockState", "(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "isSolid", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, skipLabel));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, DIR, dirField, "L" + DIR + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, DIR, dirField, "L" + DIR + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEAP, "scoreJump", "(L" + BLOCK_POS + ";L" + DIR + ";)I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LEAP, "oalgo$tryAdd", "(Ljava/util/ArrayList;L" + MUT_POS + ";L" + DIR + ";I)V", false));
    }

    // 2. EntityElokosa.checkForClingInDirection: store Iterator once instead of calling .iterator() every loop iteration
    private static void patchEntityElokosaCling(ClassNode cn) {
        MethodNode mn = findMethod(cn, "checkForClingInDirection", "(L" + VEC3 + ";)Z");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        String clipCtx = "net/minecraft/world/level/ClipContext";
        String clipBlock = "net/minecraft/world/level/ClipContext$Block";
        String clipFluid = "net/minecraft/world/level/ClipContext$Fluid";
        String blockHit = "net/minecraft/world/phys/BlockHitResult";
        String hitType = "net/minecraft/world/phys/HitResult$Type";
        String voxel = "net/minecraft/world/phys/shapes/VoxelShape";

        InsnList il = mn.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lEnd = new LabelNode();
        // Iterable<VoxelShape> blockCollisions = this.level().getBlockCollisions(this, this.getBoundingBox().expandTowards(this.getDeltaMovement().scale(0.5).add(direction)).inflate(0.2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "level", "()L" + LEVEL + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "getBoundingBox", "()L" + AABB + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "getDeltaMovement", "()L" + VEC3 + ";", false));
        il.add(new LdcInsnNode(0.5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VEC3, "scale", "(D)L" + VEC3 + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VEC3, "add", "(L" + VEC3 + ";)L" + VEC3 + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AABB, "expandTowards", "(L" + VEC3 + ";)L" + AABB + ";", false));
        il.add(new LdcInsnNode(0.2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AABB, "inflate", "(D)L" + AABB + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockCollisions", "(L" + ENTITY + ";L" + AABB + ";)Ljava/lang/Iterable;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Iterable", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2)); // it
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3)); // attempts

        Object[] loopLocals = new Object[]{ELOKOSA, VEC3, "java/util/Iterator", Opcodes.INTEGER};
        il.add(lLoop);
        il.add(fNew(loopLocals, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, voxel));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, voxel, "bounds", "()L" + AABB + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AABB, "getCenter", "()L" + VEC3 + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4)); // center
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "position", "()L" + VEC3 + ";", false));
        il.add(new InsnNode(Opcodes.DCONST_0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "getBbHeight", "()F", false));
        il.add(new LdcInsnNode(2.0f));
        il.add(new InsnNode(Opcodes.FDIV));
        il.add(new InsnNode(Opcodes.F2D));
        il.add(new InsnNode(Opcodes.DCONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VEC3, "add", "(DDD)L" + VEC3 + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5)); // start
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "level", "()L" + LEVEL + ";", false));
        il.add(new TypeInsnNode(Opcodes.NEW, clipCtx));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, clipBlock, "COLLIDER", "L" + clipBlock + ";"));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, clipFluid, "NONE", "L" + clipFluid + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, clipCtx, "<init>",
            "(L" + VEC3 + ";L" + VEC3 + ";L" + clipBlock + ";L" + clipFluid + ";L" + ENTITY + ";)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "clip", "(L" + clipCtx + ";)L" + blockHit + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6)); // result
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, blockHit, "getType", "()L" + hitType + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, hitType, "BLOCK", "L" + hitType + ";"));
        LabelNode lCont = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lCont));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, blockHit, "getLocation", "()L" + VEC3 + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, blockHit, "getDirection", "()L" + DIR + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIR, "getOpposite", "()L" + DIR + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ELOKOSA, "clingToSurface", "(L" + VEC3 + ";L" + DIR + ";)V", false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lCont);
        il.add(fNew(loopLocals, new Object[]{}));
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lEnd);
        il.add(fNew(loopLocals, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
    }

    // 3. EntityElokosaFollower / EntityUmvuthanaFollower: O(1) cached getLeader() + 20-tick fallback scan throttle
    private static void patchFollowerGetLeader(ClassNode cn) {
        String owner = cn.name;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$nextLeaderScanTick", "I", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$cachedLeaderStr", "Ljava/lang/String;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$cachedLeaderUUID", "Ljava/util/UUID;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$lastScanResult", "L" + LIVING + ";", null, null));

        // Reset scan cooldown on setLeaderUUID(Optional<UUID>)
        MethodNode setUuid = findMethod(cn, "setLeaderUUID", "(Ljava/util/Optional;)V");
        for (AbstractInsnNode insn = setUuid.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.RETURN) {
                InsnList il = new InsnList();
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$nextLeaderScanTick", "I"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new InsnNode(Opcodes.ACONST_NULL));
                il.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$cachedLeaderStr", "Ljava/lang/String;"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new InsnNode(Opcodes.ACONST_NULL));
                il.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$cachedLeaderUUID", "Ljava/util/UUID;"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new InsnNode(Opcodes.ACONST_NULL));
                il.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$lastScanResult", "L" + LIVING + ";"));
                setUuid.instructions.insertBefore(insn, il);
                break;
            }
        }

        // Helper: private static boolean oalgo$isNearSameLevel(LivingEntity self, LivingEntity other)
        MethodNode near = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$isNearSameLevel",
            "(L" + LIVING + ";L" + LIVING + ";)Z",
            null,
            null
        );
        {
            InsnList il = near.instructions;
            LabelNode lFalse = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "isRemoved", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "level", "()L" + LEVEL + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "level", "()L" + LEVEL + ";", false));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lFalse));
            // Math.abs(other.getX() - self.getX()) <= 33.0 etc.
            emitAbsDistCheck(il, "getX", lFalse);
            emitAbsDistCheck(il, "getY", lFalse);
            emitAbsDistCheck(il, "getZ", lFalse);
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lFalse);
            il.add(fNew(new Object[]{LIVING, LIVING}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
        }
        cn.methods.add(near);

        // Replace getLeader() -> does NOT mutate this.leader so tick() still calls addAsPackMember()
        MethodNode gl = findMethod(cn, "getLeader", "()L" + LIVING + ";");
        gl.instructions.clear();
        gl.tryCatchBlocks.clear();
        gl.localVariables = null;
        {
            InsnList il = gl.instructions;
            LabelNode lSlow = new LabelNode();
            LabelNode lEmpty = new LabelNode();
            LabelNode lScan = new LabelNode();
            LabelNode lHaveUuid = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lNotFound = new LabelNode();

            // 1: raw LEADER string
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "getEntityData", "()L" + SYNCH + ";", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "LEADER", "L" + DATA_ACC + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SYNCH, "get", "(L" + DATA_ACC + ";)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lEmpty));

            // Fast path: if (this.leader != null && raw.equals(this.leader.getStringUUID()) && oalgo$isNearSameLevel(this, this.leader)) return this.leader;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "leader", "L" + LIVING + ";"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lSlow));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "leader", "L" + LIVING + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "getStringUUID", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lSlow));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "leader", "L" + LIVING + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$isNearSameLevel", "(L" + LIVING + ";L" + LIVING + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lSlow));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "leader", "L" + LIVING + ";"));
            il.add(new InsnNode(Opcodes.ARETURN));

            // Rate-limited fallback scan when this.leader == null or out of range / stale
            il.add(lSlow);
            il.add(fNew(new Object[]{owner, "java/lang/String"}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ENTITY, "tickCount", "I"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "oalgo$nextLeaderScanTick", "I"));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lScan));
            // Within cooldown: return cached lastScanResult if matching UUID & valid, else null
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "oalgo$lastScanResult", "L" + LIVING + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "getStringUUID", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$isNearSameLevel", "(L" + LIVING + ";L" + LIVING + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lScan);
            il.add(fNew(new Object[]{owner, "java/lang/String"}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ENTITY, "tickCount", "I"));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 20));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$nextLeaderScanTick", "I"));

            // Parse UUID with cache
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "oalgo$cachedLeaderStr", "Ljava/lang/String;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lHaveUuid));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$cachedLeaderStr", "Ljava/lang/String;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/UUID", "fromString", "(Ljava/lang/String;)Ljava/util/UUID;", false));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$cachedLeaderUUID", "Ljava/util/UUID;"));

            il.add(lHaveUuid);
            il.add(fNew(new Object[]{owner, "java/lang/String"}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "oalgo$cachedLeaderUUID", "Ljava/util/UUID;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "level", "()L" + LEVEL + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "leaderClass", "Ljava/lang/Class;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "getBoundingBox", "()L" + AABB + ";", false));
            il.add(new LdcInsnNode(32.0));
            il.add(new LdcInsnNode(32.0));
            il.add(new LdcInsnNode(32.0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AABB, "inflate", "(DDD)L" + AABB + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getEntitiesOfClass", "(Ljava/lang/Class;L" + AABB + ";)Ljava/util/List;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            Object[] loopLocals = new Object[]{owner, "java/lang/String", "java/util/UUID", "java/util/Iterator"};
            il.add(lLoop);
            il.add(fNew(loopLocals, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNotFound));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, LIVING));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "getUUID", "()Ljava/util/UUID;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/UUID", "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$lastScanResult", "L" + LIVING + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lNotFound);
            il.add(fNew(loopLocals, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$lastScanResult", "L" + LIVING + ";"));

            il.add(lEmpty);
            il.add(fNew(new Object[]{owner, "java/lang/String"}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
    }

    private static void emitAbsDistCheck(InsnList il, String getter, LabelNode lFalse) {
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, getter, "()D", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, getter, "()D", false));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(D)D", false));
        il.add(new LdcInsnNode(33.0));
        il.add(new InsnNode(Opcodes.DCMPL));
        il.add(new JumpInsnNode(Opcodes.IFGT, lFalse));
    }

    // 4. EntityBluff$BluffNoPathGoal: cache createPath(target, 0) for 10 ticks per target
    private static void patchBluffNoPathGoal(ClassNode cn) {
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$nextPathCheckTick", "I", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$cachedNoPath", "Z", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$lastTarget", "L" + LIVING + ";", null, null));

        MethodNode origCanUse = findMethod(cn, "canUse", "()Z");
        origCanUse.name = "oalgo$origCanUse";
        origCanUse.access = Opcodes.ACC_PRIVATE;
        MethodNode origCont = findMethod(cn, "canContinueToUse", "()Z");
        origCont.name = "oalgo$origCanContinueToUse";
        origCont.access = Opcodes.ACC_PRIVATE;

        cn.methods.add(buildThrottledBluffCheck("canUse", "oalgo$origCanUse", true));
        cn.methods.add(buildThrottledBluffCheck("canContinueToUse", "oalgo$origCanContinueToUse", false));
    }

    private static MethodNode buildThrottledBluffCheck(String name, String origName, boolean checkGround) {
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, name, "()Z", null, null);
        InsnList il = mn.instructions;
        LabelNode lFalse = new LabelNode();
        LabelNode lRecompute = new LabelNode();
        // LivingEntity t = this.bluff.getTarget(); if (t == null) return false;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, BLUFF_NOPATH, "bluff", "L" + BLUFF + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLUFF, "getTarget", "()L" + LIVING + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        if (checkGround) {
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BLUFF_NOPATH, "bluff", "L" + BLUFF + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "onGround", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        }
        // int now = this.bluff.tickCount;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, BLUFF_NOPATH, "bluff", "L" + BLUFF + ";"));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, ENTITY, "tickCount", "I"));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        // if (t != oalgo$lastTarget || now >= oalgo$nextPathCheckTick) recompute
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, BLUFF_NOPATH, "oalgo$lastTarget", "L" + LIVING + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lRecompute));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, BLUFF_NOPATH, "oalgo$nextPathCheckTick", "I"));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRecompute));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, BLUFF_NOPATH, "oalgo$cachedNoPath", "Z"));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lRecompute);
        il.add(fNew(new Object[]{BLUFF_NOPATH, LIVING, Opcodes.INTEGER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, BLUFF_NOPATH, "oalgo$lastTarget", "L" + LIVING + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 10));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, BLUFF_NOPATH, "oalgo$nextPathCheckTick", "I"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLUFF_NOPATH, origName, "()Z", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, BLUFF_NOPATH, "oalgo$cachedNoPath", "Z"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lFalse);
        il.add(fNew(new Object[]{BLUFF_NOPATH, LIVING}, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    // 5. EntityBluff$BluffAttackAbility: guard null prevTargetPos in shootFissureAtTarget
    private static void patchBluffAttackAbility(ClassNode cn) {
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$ensurePrevPos",
            "(L" + LIVING + ";L" + VEC3 + ";)L" + VEC3 + ";",
            null,
            null
        );
        {
            InsnList il = helper.instructions;
            LabelNode lRet = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "position", "()L" + VEC3 + ";", false));
            il.add(new InsnNode(Opcodes.DCONST_0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "getBbHeight", "()F", false));
            il.add(new LdcInsnNode(2.0f));
            il.add(new InsnNode(Opcodes.FDIV));
            il.add(new InsnNode(Opcodes.F2D));
            il.add(new InsnNode(Opcodes.DCONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VEC3, "add", "(DDD)L" + VEC3 + ";", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lRet);
            il.add(fNew(new Object[]{LIVING, VEC3}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        cn.methods.add(helper);

        MethodNode mn = findMethod(cn, "shootFissureAtTarget", "(L" + LIVING + ";L" + VEC3 + ";F)V");
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 2));
        pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BLUFF_ATK, "oalgo$ensurePrevPos", "(L" + LIVING + ";L" + VEC3 + ";)L" + VEC3 + ";", false));
        pre.add(new VarInsnNode(Opcodes.ASTORE, 2));
        mn.instructions.insert(pre);
    }

    // 6. ServerEventHandler.onSpawnPlacementCheck: early-exit non-MONSTER + cache Monastery ResourceKey
    private static void patchServerEventHandler(ClassNode cn) {
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$monasteryKey",
            "L" + RES_KEY + ";",
            null,
            null
        ));

        MethodNode mn = findMethod(cn, "onSpawnPlacementCheck", "(L" + SPAWN_EVT + ";)V");
        // Cache ResourceKey.create(Registries.STRUCTURE, MONASTERY.getId()) inside existing method
        int replaced = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min && min.owner.equals(RES_KEY) && min.name.equals("create")) {
                AbstractInsnNode p1 = prevReal(insn); // INVOKEVIRTUAL DeferredHolder.getId
                AbstractInsnNode p2 = prevReal(p1);   // GETSTATIC StructureTypeHandler.MONASTERY
                AbstractInsnNode p3 = prevReal(p2);   // GETSTATIC Registries.STRUCTURE
                if (!(p1 instanceof MethodInsnNode m1 && m1.name.equals("getId"))
                    || !(p2 instanceof FieldInsnNode f2 && f2.name.equals("MONASTERY"))
                    || !(p3 instanceof FieldInsnNode f3 && f3.name.equals("STRUCTURE"))) {
                    throw new IllegalStateException("Unexpected sequence before ResourceKey.create in onSpawnPlacementCheck");
                }
                mn.instructions.insertBefore(p3, new MethodInsnNode(Opcodes.INVOKESTATIC, SEH, "oalgo$getMonasteryKey", "()L" + RES_KEY + ";", false));
                mn.instructions.remove(p3);
                mn.instructions.remove(p2);
                mn.instructions.remove(p1);
                mn.instructions.remove(insn);
                replaced++;
                break;
            }
        }
        if (replaced != 1) {
            throw new IllegalStateException("Expected 1 ResourceKey.create site in onSpawnPlacementCheck, got " + replaced);
        }

        MethodNode keyHelper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$getMonasteryKey", "()L" + RES_KEY + ";", null, null);
        {
            InsnList il = keyHelper.instructions;
            LabelNode lRet = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SEH, "oalgo$monasteryKey", "L" + RES_KEY + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, REGISTRIES, "STRUCTURE", "L" + RES_KEY + ";"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, STRUCT_TYPES, "MONASTERY", "L" + DEF_HOLDER + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEF_HOLDER, "getId", "()L" + ID + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RES_KEY, "create", "(L" + RES_KEY + ";L" + ID + ";)L" + RES_KEY + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, SEH, "oalgo$monasteryKey", "L" + RES_KEY + ";"));
            il.add(lRet);
            il.add(fNew(new Object[]{RES_KEY}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        cn.methods.add(keyHelper);

        // Wrap onSpawnPlacementCheck with immediate non-MONSTER guard (before getLevel/structureManager/registryAccess)
        String desc = "(L" + SPAWN_EVT + ";)V";
        mn.name = "oalgo$origOnSpawnPlacementCheck";
        mn.access = Opcodes.ACC_PRIVATE;
        MethodNode wrap = new MethodNode(Opcodes.ACC_PUBLIC, "onSpawnPlacementCheck", desc, null, null);
        // Copy @SubscribeEvent annotation onto wrapper, remove from original!
        wrap.visibleAnnotations = mn.visibleAnnotations;
        mn.visibleAnnotations = null;
        {
            InsnList il = wrap.instructions;
            LabelNode lRet = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SPAWN_EVT, "getEntityType", "()L" + ENTITY_TYPE + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY_TYPE, "getCategory", "()L" + MOB_CAT + ";", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, MOB_CAT, "MONSTER", "L" + MOB_CAT + ";"));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SEH, "oalgo$origOnSpawnPlacementCheck", desc, false));
            il.add(lRet);
            il.add(fNew(new Object[]{SEH, SPAWN_EVT}, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
        }
        cn.methods.add(wrap);
    }
}
"""

JAVA_JVM_VERIFY = r"""
import java.io.*;
import java.net.*;
import java.nio.file.*;
import java.util.*;

public class VerifyLoad {
    public static void main(String[] args) throws Exception {
        Path jar = Paths.get(args[0]);
        List<URL> urls = new ArrayList<>();
        urls.add(jar.toUri().toURL());
        for (int i = 1; i < args.length; i++) {
            Path p = Paths.get(args[i]);
            if (Files.exists(p)) urls.add(p.toUri().toURL());
        }
        try (URLClassLoader cl = new URLClassLoader(urls.toArray(new URL[0]), VerifyLoad.class.getClassLoader())) {
            String[] classes = {
                "com.bobmowzie.mowziesmobs.server.ai.ElokosaLeapGoal",
                "com.bobmowzie.mowziesmobs.server.entity.elokosa.EntityElokosa",
                "com.bobmowzie.mowziesmobs.server.entity.elokosa.EntityElokosaFollower",
                "com.bobmowzie.mowziesmobs.server.entity.umvuthana.EntityUmvuthanaFollower",
                "com.bobmowzie.mowziesmobs.server.entity.bluff.EntityBluff$BluffNoPathGoal",
                "com.bobmowzie.mowziesmobs.server.entity.bluff.EntityBluff$BluffAttackAbility",
                "com.bobmowzie.mowziesmobs.server.ServerEventHandler"
            };
            int verified = 0;
            for (String c : classes) {
                Class<?> k = Class.forName(c, false, cl);
                try {
                    k.getDeclaredMethods();
                    k.getDeclaredFields();
                } catch (NoClassDefFoundError ncdfe) {
                    String m = String.valueOf(ncdfe.getMessage());
                    if (!m.contains("net/minecraft/client/") && !m.contains("net.minecraft.client.")) {
                        throw ncdfe;
                    }
                }
                verified++;
            }
            System.out.println("JVM_VERIFY=OK (" + verified + " classes)");
        }
    }
}
"""


def _find_tool(name: str) -> str:
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Tool not found on PATH: {name}")


def _find_asm_jars() -> list[Path]:
    lab = Path(r"C:\oalgocraft\_dim_worldgen_lab\libraries\org\ow2\asm")
    if lab.is_dir():
        jars = sorted(lab.rglob("*.jar"))
        if len(jars) >= 5:
            return jars
    raise FileNotFoundError("OW2 ASM jars not found")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _extract_targets(jar_path: Path, dst_dir: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        for rel in TARGET_CLASSES:
            target = dst_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(zf.read(rel))


def _rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    import zlib
    tmp_path = jar_path.with_name(jar_path.name + ".mobai5.tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            for zi in zin.infolist():
                data = replacements.get(zi.filename)
                if data is None:
                    data = zin.read(zi.filename)
                out_zi = zipfile.ZipInfo(zi.filename, date_time=zi.date_time)
                out_zi.compress_type = zi.compress_type
                out_zi.external_attr = zi.external_attr
                out_zi.create_system = zi.create_system
                out_zi.comment = zi.comment
                out_zi.extra = b""
                if zi.filename in replacements:
                    out_zi.date_time = FIXED_ZIP_TIME
                if out_zi.compress_type == zipfile.ZIP_STORED:
                    out_zi.file_size = len(data)
                    out_zi.compress_size = len(data)
                    out_zi.CRC = zlib.crc32(data) & 0xFFFFFFFF
                    zout.writestr(out_zi, data, compress_type=zipfile.ZIP_STORED)
                else:
                    zout.writestr(out_zi, data, compress_type=out_zi.compress_type)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def _compile_helper(work: Path, asm_cp: str) -> None:
    src = work / "PatchMowziesMobAi5.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    subprocess.run([_find_tool("javac"), "-cp", asm_cp, str(src)], check=True)


def run_mode(jar_path: Path, mode: str) -> tuple[int, str]:
    asm_jars = _find_asm_jars()
    asm_cp = os.pathsep.join(str(p) for p in asm_jars)
    with tempfile.TemporaryDirectory(prefix="mm_mobai5_") as td:
        work = Path(td)
        in_dir = work / "in"
        out_dir = work / "out"
        _extract_targets(jar_path, in_dir)
        _compile_helper(work, asm_cp)
        cp = asm_cp + os.pathsep + str(work)
        res = subprocess.run(
            [_find_tool("java"), "-cp", cp, "PatchMowziesMobAi5", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        out_text = (res.stdout + res.stderr).strip()
        if mode == "patch":
            if res.returncode != 0:
                raise RuntimeError(f"ASM patch failed:\n{out_text}")
            repls: dict[str, bytes] = {}
            for p in out_dir.rglob("*.class"):
                rel = p.relative_to(out_dir).as_posix()
                repls[rel] = p.read_bytes()
            if repls:
                _rewrite_jar(jar_path, repls)
        return res.returncode, out_text


def run_jvm_verify(jar_path: Path) -> str:
    extra: list[str] = []
    lib_root = Path(r"C:\oalgocraft\_dim_worldgen_lab\libraries")
    if lib_root.is_dir():
        for j in lib_root.rglob("*.jar"):
            extra.append(str(j))
    for cand in (
        r"C:\oalgocraft\_build\missing-mods-staged\geckolib-neoforge-26.4-5.6-alpha-1.jar",
        r"C:\oalgocraft\_build\merged-suites-v5\GeckoLib-Suite-26.4.jar",
        r"C:\oalgocraft\_release_staging\v1.0.15\mods\cloth-config-neoforge-26.4.173.jar",
    ):
        if Path(cand).is_file():
            extra.append(cand)
    mods_dir = Path(r"C:\oalgocraft\_build\merged-suites-v4")
    if mods_dir.is_dir():
        for mod in mods_dir.glob("*.jar"):
            if "geckolib" in mod.name.lower():
                extra.append(str(mod))
    with tempfile.TemporaryDirectory(prefix="mm_jvm_") as td:
        work = Path(td)
        src = work / "VerifyLoad.java"
        src.write_text(JAVA_JVM_VERIFY, encoding="utf-8")
        subprocess.run([_find_tool("javac"), str(src)], check=True)
        cp_file = work / "cp.arg"
        cp_val = os.pathsep.join([str(work), str(jar_path)] + extra)
        cp_file.write_text(f'-cp\n"{cp_val.replace(chr(92), "/")}"\n', encoding="utf-8")
        res = subprocess.run(
            [_find_tool("java"), "-Xverify:all", f"@{cp_file}", "VerifyLoad", str(jar_path)],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            raise RuntimeError(f"JVM -Xverify:all failed:\n{res.stdout}\n{res.stderr}")
        return (res.stdout + res.stderr).strip()


def run_self_test(jar_path: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="mm_selftest_") as td:
        work = Path(td)
        a = work / "a.jar"
        b = work / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)

        rc0, msg0 = run_mode(a, "check")
        rc1, msg1 = run_mode(a, "patch")
        sha1 = _sha256(a)
        rc_chk, msg_chk = run_mode(a, "check")
        rc2, msg2 = run_mode(a, "patch")
        sha2 = _sha256(a)
        idem = (sha1 == sha2) and ("ALREADY_PATCHED" in msg2) and (rc_chk == 0)

        run_mode(b, "patch")
        det = (_sha256(b) == sha1)

        verify_zip_integrity(a)
        bad_jij = 0
        with zipfile.ZipFile(a, "r") as zf:
            for zi in zf.infolist():
                if zi.filename.startswith("META-INF/jarjar/") and zi.filename.endswith(".jar"):
                    if zi.compress_type != zipfile.ZIP_STORED:
                        bad_jij += 1

        jvm_msg = run_jvm_verify(a)
        print(
            f"SELF_TEST r0=({rc0},{msg0}) r1=({rc1},{msg1}) chk=({rc_chk},{msg_chk}) "
            f"r2=({rc2},{msg2}) IDEM={idem} DET={det} NEG={rc0 != 0} bad_jij={bad_jij} "
            f"sha={sha1[:12]} {jvm_msg}"
        )
        if not (idem and det and bad_jij == 0 and rc_chk == 0):
            sys.exit(2)


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if not args.jar.is_file():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2
    if args.self_test:
        run_self_test(args.jar)
        return 0
    if args.check:
        rc, msg = run_mode(args.jar, "check")
        print(msg)
        return rc
    rc, msg = run_mode(args.jar, "patch")
    print(f"{msg} sha256={_sha256(args.jar)} size={args.jar.stat().st_size}")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
