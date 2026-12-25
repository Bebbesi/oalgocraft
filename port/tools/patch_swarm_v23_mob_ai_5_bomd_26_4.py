#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for BOMD-Suite-26.4.jar (Mob AI / Tick Audit, #3584).

Fixes:
  1. capability/ChunkBlockCache:
     - Adds O(1) `oalgo$blockCounts` map (maintained in `addToChunk` / `removeFromChunk`) and
       `oalgo$hasAnyBlock(Block)` so server-wide hooks skip scanning when 0 blocks exist.
     - Prunes empty `HashSet<BlockPos>` and empty inner `HashMap` entries in `removeFromChunk`.
     - Returns `Collections.emptyList()` on miss in `getBlocksFromChunk` (zero alloc) and
       `new ArrayList<>(set)` on hit (replaces `.stream().toList()`).
  2. block/custom/MobWardBlock:
     - `canSpawn` (called via NaturalSpawnerMixin on every natural mob spawn check server-wide)
       checks `ChunkBlockCache.oalgo$hasAnyBlock(MOB_WARD)` BEFORE `ChunkPos.containing(pos)`
       and lambda allocation, avoiding 81 `new ChunkPos` + 81 `ArrayList` allocs per spawn check.
  3. block/custom/MonolithBlock:
     - `getExplosionPower` (called via ExplosionMixin on every ServerLevel.explode) checks
       `ChunkBlockCache.oalgo$hasAnyBlock(MONOLITH_BLOCK)` BEFORE `ChunkPos.containing(pos)`,
       avoiding 81 `new ChunkPos` + 81 `ArrayList` allocs per explosion.
  4. block/custom/LevitationBlockEntity:
     - `tickFlight(ServerPlayer)` (called via NeoEvents.onPlayerTick every tick per player):
       * Fixes static `HashSet<ServerPlayer> flight` memory leak (removes disconnected/removed
         players immediately and periodically prunes stale entries every 100 ticks).
       * Short-circuits with ZERO `ChunkPos`/`BlockPos`/`ArrayList`/`Stream` allocations when
         the dimension has no LevitationBlock.
       * Replaces the 25-element `ArrayList` + `ChunkPos.getBlockAt` + `offset` + `Stream` scan
         with a direct nested primitive chunk-coord loop when LevitationBlocks do exist.
  5. entity/custom/obsidilith/ObsidilithEntity:
     - `addActivePillar(BlockPos)` deduplicates entries so repeated rune links cannot bloat
       `activePillars`.
  6. entity/custom/lich/TeleportAction:
     - `lambda$performTeleport$0` checks line-of-sight and target facing direction from the
       CANDIDATE teleport position `pos` instead of `this.entity.inLineOfSight(target)` (the
       Lich's occluded old position), fixing wasted 100-attempt loops when damaged from behind.

Uses OW2 ASM 9.x `ClassReader.EXPAND_FRAMES` + `ClassWriter.COMPUTE_MAXS` (no automatic frame recomputation),
explicit `F_NEW` `FrameNode`s, `CheckClassAdapter`, `BasicVerifier`, and real JVM `java -Xverify:all`.
Preserves `ZIP_STORED` + timestamps + metadata on unmodified entries.

Usage:
    python port/tools/patch_swarm_v23_mob_ai_5_bomd_26_4.py --check [jar]
    python port/tools/patch_swarm_v23_mob_ai_5_bomd_26_4.py --apply [jar]
    python port/tools/patch_swarm_v23_mob_ai_5_bomd_26_4.py --self-test [jar]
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\BOMD-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

TARGET_CLASSES = (
    "com/cerbon/bosses_of_mass_destruction/capability/ChunkBlockCache.class",
    "com/cerbon/bosses_of_mass_destruction/block/custom/MobWardBlock.class",
    "com/cerbon/bosses_of_mass_destruction/block/custom/MonolithBlock.class",
    "com/cerbon/bosses_of_mass_destruction/block/custom/LevitationBlockEntity.class",
    "com/cerbon/bosses_of_mass_destruction/entity/custom/obsidilith/ObsidilithEntity.class",
    "com/cerbon/bosses_of_mass_destruction/entity/custom/lich/TeleportAction.class",
)

MARKER_FIELD = "oalgo$blockCounts"

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchBomdMobAi5 {
    private static final String CACHE = "com/cerbon/bosses_of_mass_destruction/capability/ChunkBlockCache";
    private static final String CAPS = "com/cerbon/bosses_of_mass_destruction/capability/util/BMDCapabilities";
    private static final String BLOCKS = "com/cerbon/bosses_of_mass_destruction/block/BMDBlocks";
    private static final String REG_ENTRY = "com/cerbon/cerbons_api/api/registry/RegistryEntry";
    private static final String MOB_WARD = "com/cerbon/bosses_of_mass_destruction/block/custom/MobWardBlock";
    private static final String MONOLITH = "com/cerbon/bosses_of_mass_destruction/block/custom/MonolithBlock";
    private static final String LEV_BE = "com/cerbon/bosses_of_mass_destruction/block/custom/LevitationBlockEntity";
    private static final String OBSIDILITH = "com/cerbon/bosses_of_mass_destruction/entity/custom/obsidilith/ObsidilithEntity";
    private static final String TELEPORT = "com/cerbon/bosses_of_mass_destruction/entity/custom/lich/TeleportAction";
    private static final String VEC_UTILS = "com/cerbon/cerbons_api/api/static_utilities/VecUtils";
    private static final String MOB_UTILS = "com/cerbon/cerbons_api/api/static_utilities/MobUtils";
    private static final String MATH_UTILS = "com/cerbon/cerbons_api/api/static_utilities/MathUtils";
    private static final String VANILLA_COPIES = "com/cerbon/bosses_of_mass_destruction/util/VanillaCopiesServer";

    private static final String BLOCK = "net/minecraft/world/level/block/Block";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String MUT_POS = "net/minecraft/core/BlockPos$MutableBlockPos";
    private static final String CHUNK_POS = "net/minecraft/world/level/ChunkPos";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    private static final String SERVER_PLAYER = "net/minecraft/server/level/ServerPlayer";
    private static final String ENTITY = "net/minecraft/world/entity/Entity";
    private static final String VEC3 = "net/minecraft/world/phys/Vec3";
    private static final String AABB = "net/minecraft/world/phys/AABB";
    private static final String ABILITIES = "net/minecraft/world/entity/player/Abilities";
    private static final String PKT_ABILITIES = "net/minecraft/network/protocol/game/ClientboundPlayerAbilitiesPacket";
    private static final String PKT_LISTENER = "net/minecraft/server/network/ServerGamePacketListenerImpl";
    private static final String PKT = "net/minecraft/network/protocol/Packet";
    private static final String CIR = "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable";
    private static final String SPAWN_PRED = "com/cerbon/bosses_of_mass_destruction/entity/spawn/MobEntitySpawnPredicate";
    private static final String BLOCK_GETTER = "net/minecraft/world/level/BlockGetter";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        Files.createDirectories(outDir);

        boolean allPatched = true;
        boolean anyPatched = false;

        for (String rel : new String[]{
            CACHE + ".class",
            MOB_WARD + ".class",
            MONOLITH + ".class",
            LEV_BE + ".class",
            OBSIDILITH + ".class",
            TELEPORT + ".class"
        }) {
            ClassNode cn = readClass(inDir.resolve(rel));
            boolean isPatched;
            switch (cn.name) {
                case CACHE:
                    isPatched = hasField(cn, "oalgo$blockCounts") && hasMethod(cn, "oalgo$hasAnyBlock", "(L" + BLOCK + ";)Z");
                    break;
                case MOB_WARD:
                    isPatched = hasMethod(cn, "oalgo$origCanSpawn", "(L" + SERVER_LEVEL + ";L" + MUT_POS + ";L" + CIR + ";)V");
                    break;
                case MONOLITH:
                    isPatched = hasMethod(cn, "oalgo$origGetExplosionPower", "(L" + SERVER_LEVEL + ";L" + BLOCK_POS + ";F)F");
                    break;
                case LEV_BE:
                    isPatched = hasMethod(cn, "oalgo$pruneDisconnected", "()V");
                    break;
                case OBSIDILITH:
                    isPatched = hasObsidilithDedup(cn);
                    break;
                case TELEPORT:
                    isPatched = hasMethod(cn, "oalgo$canSpawnWithCandidateLos",
                        "(L" + SPAWN_PRED + ";L" + SERVER_PLAYER + ";L" + VEC3 + ";L" + ENTITY + ";)Z");
                    break;
                default:
                    throw new IllegalStateException("Unexpected class: " + cn.name);
            }
            if (isPatched) {
                anyPatched = true;
            } else {
                allPatched = false;
            }
            if ("patch".equals(mode)) {
                boolean changed = false;
                if (!isPatched) {
                    switch (cn.name) {
                        case CACHE: patchChunkBlockCache(cn); break;
                        case MOB_WARD: patchMobWardBlock(cn); break;
                        case MONOLITH: patchMonolithBlock(cn); break;
                        case LEV_BE: patchLevitationBlockEntity(cn); break;
                        case OBSIDILITH: patchObsidilithEntity(cn); break;
                        case TELEPORT: patchTeleportAction(cn); break;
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
        byte[] bytes = Files.readAllBytes(p);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();

        ClassReader cr = new ClassReader(bytes);
        CheckClassAdapter cca = new CheckClassAdapter(new ClassVisitor(Opcodes.ASM9) {}, false);
        cr.accept(cca, 0);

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

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return true;
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Method not found: " + cn.name + "." + name + desc);
    }

    private static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    private static boolean hasObsidilithDedup(ClassNode cn) {
        MethodNode mn = findMethod(cn, "addActivePillar", "(L" + BLOCK_POS + ";)V");
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode min && min.name.equals("contains") && min.owner.equals("java/util/List")) {
                return true;
            }
        }
        return false;
    }

    // 1. ChunkBlockCache: O(1) block count index + empty-map pruning + zero-alloc empty list
    private static void patchChunkBlockCache(ClassNode cn) {
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL,
            "oalgo$blockCounts",
            "Ljava/util/HashMap;",
            "Ljava/util/HashMap<L" + BLOCK + ";Ljava/lang/Integer;>;",
            null
        ));

        // Initialize oalgo$blockCounts in <init>()V before RETURN
        MethodNode init = findMethod(cn, "<init>", "()V");
        for (AbstractInsnNode insn = init.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.RETURN) {
                InsnList il = new InsnList();
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "()V", false));
                il.add(new FieldInsnNode(Opcodes.PUTFIELD, CACHE, "oalgo$blockCounts", "Ljava/util/HashMap;"));
                init.instructions.insertBefore(insn, il);
                break;
            }
        }

        // public boolean oalgo$hasAnyBlock(Block block)
        MethodNode hasAny = new MethodNode(Opcodes.ACC_PUBLIC, "oalgo$hasAnyBlock", "(L" + BLOCK + ";)Z", null, null);
        {
            InsnList il = hasAny.instructions;
            LabelNode lFalse = new LabelNode();
            LabelNode lTrue = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, CACHE, "oalgo$blockCounts", "Ljava/util/HashMap;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, CACHE, "oalgo$blockCounts", "Ljava/util/HashMap;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
            il.add(new JumpInsnNode(Opcodes.IFLE, lFalse));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lFalse);
            il.add(fNew(new Object[]{CACHE, BLOCK}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
        }
        cn.methods.add(hasAny);

        // Replace addToChunk
        MethodNode add = findMethod(cn, "addToChunk", "(L" + CHUNK_POS + ";L" + BLOCK + ";L" + BLOCK_POS + ";)V");
        add.instructions.clear();
        add.tryCatchBlocks.clear();
        add.localVariables = null;
        {
            InsnList il = add.instructions;
            LabelNode lHaveChunk = new LabelNode();
            LabelNode lHaveSet = new LabelNode();
            LabelNode lDone = new LabelNode();
            LabelNode lInc = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, CACHE, "map", "Ljava/util/HashMap;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/HashMap"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveChunk));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, CACHE, "map", "Ljava/util/HashMap;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.POP));

            il.add(lHaveChunk);
            il.add(fNew(new Object[]{CACHE, CHUNK_POS, BLOCK, BLOCK_POS, "java/util/HashMap"}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/HashSet"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveSet));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashSet"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashSet", "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.POP));

            il.add(lHaveSet);
            il.add(fNew(new Object[]{CACHE, CHUNK_POS, BLOCK, BLOCK_POS, "java/util/HashMap", "java/util/HashSet"}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashSet", "add", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, CACHE, "oalgo$blockCounts", "Ljava/util/HashMap;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, CACHE, "oalgo$blockCounts", "Ljava/util/HashMap;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lInc));
            il.add(new InsnNode(Opcodes.ICONST_1));
            LabelNode lBox = new LabelNode();
            il.add(new JumpInsnNode(Opcodes.GOTO, lBox));
            il.add(lInc);
            il.add(fNew(new Object[]{CACHE, CHUNK_POS, BLOCK, BLOCK_POS, "java/util/HashMap", "java/util/HashSet", "java/lang/Integer"}, new Object[]{"java/util/HashMap", BLOCK}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(lBox);
            il.add(fNew(new Object[]{CACHE, CHUNK_POS, BLOCK, BLOCK_POS, "java/util/HashMap", "java/util/HashSet", "java/lang/Integer"}, new Object[]{"java/util/HashMap", BLOCK, Opcodes.INTEGER}));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.POP));

            il.add(lDone);
            il.add(fNew(new Object[]{CACHE, CHUNK_POS, BLOCK, BLOCK_POS, "java/util/HashMap", "java/util/HashSet"}, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        // Replace getBlocksFromChunk (zero-alloc emptyList on miss, ArrayList copy on hit)
        MethodNode getBlocks = findMethod(cn, "getBlocksFromChunk", "(L" + CHUNK_POS + ";L" + BLOCK + ";)Ljava/util/List;");
        getBlocks.instructions.clear();
        getBlocks.tryCatchBlocks.clear();
        getBlocks.localVariables = null;
        {
            InsnList il = getBlocks.instructions;
            LabelNode lEmpty = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, CACHE, "map", "Ljava/util/HashMap;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, CACHE, "map", "Ljava/util/HashMap;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/HashMap"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/HashSet"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashSet", "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lEmpty));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lEmpty);
            il.add(fNew(new Object[]{CACHE, CHUNK_POS, BLOCK}, new Object[]{}));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        // Replace removeFromChunk (decrement count, prune empty sets and maps)
        MethodNode rem = findMethod(cn, "removeFromChunk", "(L" + CHUNK_POS + ";L" + BLOCK + ";L" + BLOCK_POS + ";)V");
        rem.instructions.clear();
        rem.tryCatchBlocks.clear();
        rem.localVariables = null;
        {
            InsnList il = rem.instructions;
            LabelNode lDone = new LabelNode();
            LabelNode lAfterCount = new LabelNode();
            LabelNode lRemoveCount = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, CACHE, "map", "Ljava/util/HashMap;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/HashMap"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/HashSet"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashSet", "remove", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));

            // decrement oalgo$blockCounts
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, CACHE, "oalgo$blockCounts", "Ljava/util/HashMap;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lAfterCount));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new JumpInsnNode(Opcodes.IFLE, lRemoveCount));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, CACHE, "oalgo$blockCounts", "Ljava/util/HashMap;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lAfterCount));

            il.add(lRemoveCount);
            il.add(fNew(new Object[]{CACHE, CHUNK_POS, BLOCK, BLOCK_POS, "java/util/HashMap", "java/util/HashSet", "java/lang/Integer", Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, CACHE, "oalgo$blockCounts", "Ljava/util/HashMap;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.POP));

            il.add(lAfterCount);
            il.add(fNew(new Object[]{CACHE, CHUNK_POS, BLOCK, BLOCK_POS, "java/util/HashMap", "java/util/HashSet"}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashSet", "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, CACHE, "map", "Ljava/util/HashMap;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.POP));

            il.add(lDone);
            il.add(fNew(new Object[]{CACHE, CHUNK_POS, BLOCK, BLOCK_POS}, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
        }
    }

    // 2. MobWardBlock: fast-exit before ChunkPos.containing + lambda allocation when no MOB_WARD exists
    private static void patchMobWardBlock(ClassNode cn) {
        String desc = "(L" + SERVER_LEVEL + ";L" + MUT_POS + ";L" + CIR + ";)V";
        MethodNode orig = findMethod(cn, "canSpawn", desc);
        orig.name = "oalgo$origCanSpawn";
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC;

        MethodNode wrap = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "canSpawn", desc, null, null);
        InsnList il = wrap.instructions;
        LabelNode lRet = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CIR, "getReturnValue", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CAPS, "getChunkBlockCache", "(L" + LEVEL + ";)Ljava/util/Optional;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, CACHE));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, BLOCKS, "MOB_WARD", "L" + REG_ENTRY + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, REG_ENTRY, "get", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, BLOCK));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CACHE, "oalgo$hasAnyBlock", "(L" + BLOCK + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MOB_WARD, "oalgo$origCanSpawn", desc, false));
        il.add(lRet);
        il.add(fNew(new Object[]{SERVER_LEVEL, MUT_POS, CIR}, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(wrap);
    }

    // 3. MonolithBlock: fast-exit before ChunkPos.containing when no MONOLITH_BLOCK exists
    private static void patchMonolithBlock(ClassNode cn) {
        String desc = "(L" + SERVER_LEVEL + ";L" + BLOCK_POS + ";F)F";
        MethodNode orig = findMethod(cn, "getExplosionPower", desc);
        orig.name = "oalgo$origGetExplosionPower";
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC;

        MethodNode wrap = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "getExplosionPower", desc, null, null);
        InsnList il = wrap.instructions;
        LabelNode lPass = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CAPS, "getChunkBlockCache", "(L" + LEVEL + ";)Ljava/util/Optional;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lPass));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, CACHE));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, BLOCKS, "MONOLITH_BLOCK", "L" + REG_ENTRY + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, REG_ENTRY, "get", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, BLOCK));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CACHE, "oalgo$hasAnyBlock", "(L" + BLOCK + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lPass));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.FLOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MONOLITH, "oalgo$origGetExplosionPower", desc, false));
        il.add(new InsnNode(Opcodes.FRETURN));
        il.add(lPass);
        il.add(fNew(new Object[]{SERVER_LEVEL, BLOCK_POS, Opcodes.FLOAT}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.FLOAD, 2));
        il.add(new InsnNode(Opcodes.FRETURN));
        cn.methods.add(wrap);
    }

    // 4. LevitationBlockEntity: prune disconnected ServerPlayers + zero-alloc fast path
    private static void patchLevitationBlockEntity(ClassNode cn) {
        MethodNode prune = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$pruneDisconnected", "()V", null, null);
        {
            InsnList il = prune.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lEnd = new LabelNode();
            LabelNode lRemove = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, LEV_BE, "flight", "Ljava/util/HashSet;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashSet", "iterator", "()Ljava/util/Iterator;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(lLoop);
            il.add(fNew(new Object[]{"java/util/Iterator"}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SERVER_PLAYER));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "isRemoved", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRemove));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "hasDisconnected", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
            il.add(lRemove);
            il.add(fNew(new Object[]{"java/util/Iterator", SERVER_PLAYER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "remove", "()V", true));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lEnd);
            il.add(fNew(new Object[]{"java/util/Iterator"}, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
        }
        cn.methods.add(prune);

        MethodNode tf = findMethod(cn, "tickFlight", "(L" + SERVER_PLAYER + ";)V");
        tf.instructions.clear();
        tf.tryCatchBlocks.clear();
        tf.localVariables = null;
        {
            InsnList il = tf.instructions;
            LabelNode lRemoveSelf = new LabelNode();
            LabelNode lAfterSelf = new LabelNode();
            LabelNode lAfterPrune = new LabelNode();
            LabelNode lAfterScan = new LabelNode();
            LabelNode lLoopX = new LabelNode();
            LabelNode lLoopZ = new LabelNode();
            LabelNode lNextZ = new LabelNode();
            LabelNode lNextX = new LabelNode();
            LabelNode lInner = new LabelNode();
            LabelNode lNextI = new LabelNode();
            LabelNode lFound = new LabelNode();
            LabelNode lCheckHas = new LabelNode();
            LabelNode lHasTrue = new LabelNode();
            LabelNode lDone = new LabelNode();
            LabelNode lNoDisable = new LabelNode();

            // if (player.isRemoved() || player.hasDisconnected()) { flight.remove(player); return; }
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "isRemoved", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRemoveSelf));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "hasDisconnected", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lAfterSelf));
            il.add(lRemoveSelf);
            il.add(fNew(new Object[]{SERVER_PLAYER}, new Object[]{}));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, LEV_BE, "flight", "Ljava/util/HashSet;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashSet", "remove", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.RETURN));

            // if (!flight.isEmpty() && player.tickCount % 100 == 0) oalgo$pruneDisconnected();
            il.add(lAfterSelf);
            il.add(fNew(new Object[]{SERVER_PLAYER}, new Object[]{}));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, LEV_BE, "flight", "Ljava/util/HashSet;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashSet", "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lAfterPrune));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ENTITY, "tickCount", "I"));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 100));
            il.add(new InsnNode(Opcodes.IREM));
            il.add(new JumpInsnNode(Opcodes.IFNE, lAfterPrune));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LEV_BE, "oalgo$pruneDisconnected", "()V", false));

            // boolean hasLevitation = false;
            il.add(lAfterPrune);
            il.add(fNew(new Object[]{SERVER_PLAYER}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 1)); // hasLevitation
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "level", "()L" + SERVER_LEVEL + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2)); // level
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CAPS, "getChunkBlockCache", "(L" + LEVEL + ";)Ljava/util/Optional;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3)); // opt
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lAfterScan));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, CACHE));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4)); // cache
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, BLOCKS, "LEVITATION_BLOCK", "L" + REG_ENTRY + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, REG_ENTRY, "get", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, BLOCK));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5)); // levBlock
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CACHE, "oalgo$hasAnyBlock", "(L" + BLOCK + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lAfterScan));

            // Slow path (at least 1 LevitationBlock exists in dimension)
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "blockPosition", "()L" + BLOCK_POS + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6)); // bp
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new InsnNode(Opcodes.ISHR));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7)); // cx
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new InsnNode(Opcodes.ISHR));
            il.add(new VarInsnNode(Opcodes.ISTORE, 8)); // cz
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "position", "()L" + VEC3 + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9)); // playerPos

            il.add(new InsnNode(Opcodes.ICONST_M1));
            il.add(new InsnNode(Opcodes.ICONST_M1));
            il.add(new InsnNode(Opcodes.IADD)); // -2
            il.add(new VarInsnNode(Opcodes.ISTORE, 10)); // dx
            Object[] loopLocals = new Object[]{
                SERVER_PLAYER, Opcodes.INTEGER, SERVER_LEVEL, "java/util/Optional",
                CACHE, BLOCK, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, VEC3, Opcodes.INTEGER
            };
            il.add(lLoopX);
            il.add(fNew(loopLocals, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lAfterScan));

            il.add(new IntInsnNode(Opcodes.BIPUSH, -2));
            il.add(new VarInsnNode(Opcodes.ISTORE, 11)); // dz
            Object[] loopZLocals = new Object[]{
                SERVER_PLAYER, Opcodes.INTEGER, SERVER_LEVEL, "java/util/Optional",
                CACHE, BLOCK, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, VEC3, Opcodes.INTEGER, Opcodes.INTEGER
            };
            il.add(lLoopZ);
            il.add(fNew(loopZLocals, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lNextX));

            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new TypeInsnNode(Opcodes.NEW, CHUNK_POS));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CHUNK_POS, "<init>", "(II)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CACHE, "getBlocksFromChunk", "(L" + CHUNK_POS + ";L" + BLOCK + ";)Ljava/util/List;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 12)); // blocks
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 13)); // sz
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 14)); // i

            Object[] innerLocals = new Object[]{
                SERVER_PLAYER, Opcodes.INTEGER, SERVER_LEVEL, "java/util/Optional",
                CACHE, BLOCK, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, VEC3,
                Opcodes.INTEGER, Opcodes.INTEGER, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER
            };
            il.add(lInner);
            il.add(fNew(innerLocals, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 14));
            il.add(new VarInsnNode(Opcodes.ILOAD, 13));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lNextZ));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new VarInsnNode(Opcodes.ILOAD, 14));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, BLOCK_POS));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, VEC_UTILS, "asVec3", "(L" + BLOCK_POS + ";)L" + VEC3 + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LEV_BE, "getAffectingBox", "(L" + LEVEL + ";L" + VEC3 + ";)L" + AABB + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AABB, "contains", "(L" + VEC3 + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lFound));
            il.add(lNextI);
            il.add(new IincInsnNode(14, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lInner));

            il.add(lFound);
            il.add(fNew(innerLocals, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new VarInsnNode(Opcodes.ISTORE, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lAfterScan));

            il.add(lNextZ);
            il.add(fNew(loopZLocals, new Object[]{}));
            il.add(new IincInsnNode(11, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoopZ));

            il.add(lNextX);
            il.add(fNew(loopLocals, new Object[]{}));
            il.add(new IincInsnNode(10, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoopX));

            il.add(lAfterScan);
            il.add(fNew(new Object[]{SERVER_PLAYER, Opcodes.INTEGER}, new Object[]{}));
            il.add(lCheckHas);
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNE, lHasTrue));

            // !hasLevitation
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, LEV_BE, "flight", "Ljava/util/HashSet;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashSet", "contains", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "isCreative", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lNoDisable));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "isSpectator", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lNoDisable));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "getAbilities", "()L" + ABILITIES + ";", false));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, ABILITIES, "mayfly", "Z"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "getAbilities", "()L" + ABILITIES + ";", false));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, ABILITIES, "flying", "Z"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, SERVER_PLAYER, "connection", "L" + PKT_LISTENER + ";"));
            il.add(new TypeInsnNode(Opcodes.NEW, PKT_ABILITIES));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "getAbilities", "()L" + ABILITIES + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, PKT_ABILITIES, "<init>", "(L" + ABILITIES + ";)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PKT_LISTENER, "send", "(L" + PKT + ";)V", false));
            il.add(lNoDisable);
            il.add(fNew(new Object[]{SERVER_PLAYER, Opcodes.INTEGER}, new Object[]{}));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, LEV_BE, "flight", "Ljava/util/HashSet;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashSet", "remove", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.RETURN));

            // hasLevitation
            il.add(lHasTrue);
            il.add(fNew(new Object[]{SERVER_PLAYER, Opcodes.INTEGER}, new Object[]{}));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, LEV_BE, "flight", "Ljava/util/HashSet;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashSet", "contains", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lDone));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, LEV_BE, "flight", "Ljava/util/HashSet;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashSet", "add", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "getAbilities", "()L" + ABILITIES + ";", false));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ABILITIES, "mayfly", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFNE, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "getAbilities", "()L" + ABILITIES + ";", false));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, ABILITIES, "mayfly", "Z"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, SERVER_PLAYER, "connection", "L" + PKT_LISTENER + ";"));
            il.add(new TypeInsnNode(Opcodes.NEW, PKT_ABILITIES));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "getAbilities", "()L" + ABILITIES + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, PKT_ABILITIES, "<init>", "(L" + ABILITIES + ";)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PKT_LISTENER, "send", "(L" + PKT + ";)V", false));

            il.add(lDone);
            il.add(fNew(new Object[]{SERVER_PLAYER, Opcodes.INTEGER}, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
        }
    }

    // 5. ObsidilithEntity: deduplicate activePillars
    private static void patchObsidilithEntity(ClassNode cn) {
        MethodNode mn = findMethod(cn, "addActivePillar", "(L" + BLOCK_POS + ";)V");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        LabelNode lEnd = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OBSIDILITH, "activePillars", "Ljava/util/List;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "contains", "(Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OBSIDILITH, "activePillars", "Ljava/util/List;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lEnd);
        il.add(fNew(new Object[]{OBSIDILITH, BLOCK_POS}, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
    }

    // 6. TeleportAction: evaluate line-of-sight from candidate position pos instead of old Lich pos
    private static void patchTeleportAction(ClassNode cn) {
        String helperDesc = "(L" + SPAWN_PRED + ";L" + SERVER_PLAYER + ";L" + VEC3 + ";L" + ENTITY + ";)Z";
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$canSpawnWithCandidateLos", helperDesc, null, null);
        {
            InsnList il = helper.instructions;
            LabelNode lFalse = new LabelNode();
            // if (!spawnPredicate.canSpawn(pos, e)) return false;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SPAWN_PRED, "canSpawn", "(L" + VEC3 + ";L" + ENTITY + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
            // Vec3 candidateEye = pos.add(0.0, (double) e.getEyeHeight(), 0.0);
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.DCONST_0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "getEyeHeight", "()F", false));
            il.add(new InsnNode(Opcodes.F2D));
            il.add(new InsnNode(Opcodes.DCONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VEC3, "add", "(DDD)L" + VEC3 + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            // Vec3 targetEye = MobUtils.eyePos(target);
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MOB_UTILS, "eyePos", "(L" + ENTITY + ";)L" + VEC3 + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            // if (!VanillaCopiesServer.hasDirectLineOfSight(candidateEye, targetEye, target.level(), e)) return false;
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "level", "()L" + SERVER_LEVEL + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, VANILLA_COPIES, "hasDirectLineOfSight",
                "(L" + VEC3 + ";L" + VEC3 + ";L" + BLOCK_GETTER + ";L" + ENTITY + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
            // return MathUtils.facingSameDirection(target.getLookAngle(), MathUtils.unNormedDirection(targetEye, candidateEye));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "getLookAngle", "()L" + VEC3 + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MATH_UTILS, "unNormedDirection", "(L" + VEC3 + ";L" + VEC3 + ";)L" + VEC3 + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MATH_UTILS, "facingSameDirection", "(L" + VEC3 + ";L" + VEC3 + ";)Z", false));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lFalse);
            il.add(fNew(new Object[]{SPAWN_PRED, SERVER_PLAYER, VEC3, ENTITY}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
        }
        cn.methods.add(helper);

        MethodNode lam = findMethod(cn, "lambda$performTeleport$0", helperDesc);
        lam.instructions.clear();
        lam.tryCatchBlocks.clear();
        lam.localVariables = null;
        InsnList il = lam.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TELEPORT, "oalgo$canSpawnWithCandidateLos", helperDesc, false));
        il.add(new InsnNode(Opcodes.IRETURN));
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
            if (Files.exists(p)) {
                urls.add(p.toUri().toURL());
            }
        }
        try (URLClassLoader cl = new URLClassLoader(urls.toArray(new URL[0]), VerifyLoad.class.getClassLoader())) {
            String[] classes = {
                "com.cerbon.bosses_of_mass_destruction.capability.ChunkBlockCache",
                "com.cerbon.bosses_of_mass_destruction.block.custom.MobWardBlock",
                "com.cerbon.bosses_of_mass_destruction.block.custom.MonolithBlock",
                "com.cerbon.bosses_of_mass_destruction.block.custom.LevitationBlockEntity",
                "com.cerbon.bosses_of_mass_destruction.entity.custom.obsidilith.ObsidilithEntity",
                "com.cerbon.bosses_of_mass_destruction.entity.custom.lich.TeleportAction"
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
    raise FileNotFoundError("OW2 ASM jars (asm, asm-analysis, asm-commons, asm-tree, asm-util) not found")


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
                    import zlib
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
    src = work / "PatchBomdMobAi5.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    subprocess.run([_find_tool("javac"), "-cp", asm_cp, str(src)], check=True)


def run_mode(jar_path: Path, mode: str) -> tuple[int, str]:
    asm_jars = _find_asm_jars()
    asm_cp = os.pathsep.join(str(p) for p in asm_jars)
    with tempfile.TemporaryDirectory(prefix="bomd_mobai5_") as td:
        work = Path(td)
        in_dir = work / "in"
        out_dir = work / "out"
        _extract_targets(jar_path, in_dir)
        _compile_helper(work, asm_cp)
        cp = asm_cp + os.pathsep + str(work)
        res = subprocess.run(
            [_find_tool("java"), "-cp", cp, "PatchBomdMobAi5", mode, str(in_dir), str(out_dir)],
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
    extra = [
        r"C:\oalgocraft\_dim_worldgen_lab\libraries\net\neoforged\minecraft-server-patched\26.4.0.32-beta\minecraft-server-patched-26.4.0.32-beta.jar",
        r"C:\oalgocraft\_dim_worldgen_lab\libraries\net\neoforged\neoforge\26.4.0.32-beta\neoforge-26.4.0.32-beta-universal.jar",
        r"C:\oalgocraft\_dim_worldgen_lab\libraries\org\spongepowered\mixin\0.8.7\mixin-0.8.7.jar",
    ]
    lib_root = Path(r"C:\oalgocraft\_dim_worldgen_lab\libraries")
    if lib_root.is_dir():
        for j in lib_root.rglob("*.jar"):
            s = str(j)
            if s not in extra:
                extra.append(s)
    # Include geckolib / cloth-config referenced by entity/block classes if present
    for cand in (
        r"C:\oalgocraft\_build\missing-mods-staged\geckolib-neoforge-26.4-5.6-alpha-1.jar",
        r"C:\oalgocraft\_build\merged-suites-v5\GeckoLib-Suite-26.4.jar",
        r"C:\oalgocraft\_release_staging\v1.0.15\mods\cloth-config-neoforge-26.4.173.jar",
    ):
        if Path(cand).is_file() and cand not in extra:
            extra.append(cand)
    mods_dir = jar_path.parent
    for mod in mods_dir.glob("*.jar"):
        if mod != jar_path and ("geckolib" in mod.name.lower() or "cloth" in mod.name.lower()):
            if str(mod) not in extra:
                extra.append(str(mod))
    with tempfile.TemporaryDirectory(prefix="bomd_jvm_") as td:
        work = Path(td)
        src = work / "VerifyLoad.java"
        src.write_text(JAVA_JVM_VERIFY, encoding="utf-8")
        subprocess.run([_find_tool("javac"), str(src)], check=True)
        # Keep command line short with @argfile
        cp_file = work / "cp.arg"
        cp_val = os.pathsep.join([str(work)] + [str(jar_path)] + extra)
        cp_file.write_text(f'-cp\n"{cp_val.replace(chr(92), "/")}"\n', encoding="utf-8")
        res = subprocess.run(
            [_find_tool("java"), "-Xverify:all", f"@{cp_file}", "VerifyLoad", str(jar_path)] + [],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            raise RuntimeError(f"JVM -Xverify:all failed:\n{res.stdout}\n{res.stderr}")
        return (res.stdout + res.stderr).strip()


def run_self_test(jar_path: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="bomd_selftest_") as td:
        work = Path(td)
        a = work / "a.jar"
        b = work / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)

        rc0, msg0 = run_mode(a, "check")
        neg_ok = rc0 == 1 or "ALREADY_PATCHED" in msg0 or "CHECK=PATCHED" in msg0
        rc1, msg1 = run_mode(a, "patch")
        sha1 = _sha256(a)
        rc_chk, msg_chk = run_mode(a, "check")
        rc2, msg2 = run_mode(a, "patch")
        sha2 = _sha256(a)
        idem = (sha1 == sha2) and ("ALREADY_PATCHED" in msg2) and (rc_chk == 0)

        run_mode(b, "patch")
        det = (_sha256(b) == sha1)

        # Verify patched class bytes extracted match cleanly
        verify_zip_integrity(a)
        # Check bad_jij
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
