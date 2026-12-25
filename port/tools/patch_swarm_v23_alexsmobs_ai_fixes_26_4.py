#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for AlexsMobs-Suite-26.4.jar
Mob AI, correctness, crash & tick-loop performance fixes (#3584).

Fixes (15 classes):
1. AMWorldData.get(Level):
   - Cache-key bug: looked up `dataMap.get(overworld)` but inserted `dataMap.put(level, data)`.
     When called with any non-Overworld dimension, `overworld` stayed absent forever, causing
     `computeIfAbsent` + `setDirty()` on every single tick of every dimension (720x/s disk churn).
   - Null-check `overworld` before calling `getDataStorage()`.
2. ServerEvents:
   - onLevelTick(Level): gate `AMWorldData.get(level).tickPupfish()` to server-side `Level.OVERWORLD`
     only (previously ticked Overworld pupfish chunk search 36x/tick across all dimensions,
     triggering `NoiseBasedChunkGenerator.getBaseColumn` 36x too often). Keeps `patch_swarm_v23_alexsmobs_tick_opt_26_4.py`
     invariants intact (`frames.get(3)` still has `[OWNER, LEVEL]`).
   - onPlayerAttackEntityEvent(AttackEntityEvent): Tiger's Blessing AABB passed `player.getZ() + 32.0`
     as `maxX` instead of `player.getX() + 32.0` (breaking Tiger's Blessing when `x > z + 64` and
     scanning an enormous X span when `x << z`).
   - onLivingUpdate(LivingEntity): Bison Fur powder-snow `BlockPos` used `(int)` truncation (`D2I`)
     instead of `Mth.floor(double)` (off-by-1 at negative coordinates).
3. TileEntityLeafcutterAnthill.shrinkFungus():
   - Both `setValue(BlockLeafcutterAntChamber.FUNGUS, ...)` calls used `Math.min(0, f - 1)` /
     `Math.min(f - 1, 0)` instead of `Math.max(...)`, wiping fungus from 5 to 0 and throwing
     `IllegalArgumentException` (`-1` not in `0..5`) when `fungus == 0`.
4. citadel/.../ChunkCache.getTileEntity(BlockPos, EntityCreationType):
   - Missing null check on `this.chunkArray[cx][cz]` (populated via `orElse(null)` in constructor,
     unlike `getBlockState`/`getFluidState` which already null-check it).
5. EntityLaviathan.tick():
   - Throttle the 60x60x60 (`inflate(30.0)`) `HEALTHY_MOSQUITOES` lure scan inside `isChilling()`
     to `(this.tickCount & 7) == 0` (every 8 ticks; `chillTime` refreshes to `>= 20` ticks).
6. EntityTasmanianDevil.tick():
   - Throttle the 32x16x32 (`inflate(16, 8, 16)`) monster-scare scan to `scareMobsTime % 5 == 0`
     (matching the existing `LandRandomPos.getPosAway` cadence inside the loop; `scareMobsTime`
     starts at `40` so it still triggers on tick 1 and decrements every tick).
7. Multipart `pushEntities()` / `collideWithNearbyEntities()` zero-alloc loops (9 classes):
   - EntityAnaconda, EntityBoneSerpent, EntityCentipedeHead, EntityVoidWorm (4 heads)
   - EntityAnacondaPart, EntityBoneSerpentPart, EntityCentipedeBody, EntityVoidWormPart, EntityCachalotPart (5 parts)
   - Replace per-segment per-tick `list.stream().filter(...).forEach(...)` (allocating Stream + 2 lambdas)
     with an indexed `for (int i = 0, n = list.size(); i < n; i++)` loop invoking the existing static
     filter predicate and `Entity.push(...)`.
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

from jar_tools import find_asm_classpath, find_java_tools, rewrite_jar_atomic, sha256_file

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\AlexsMobs-Suite-26.4.jar")

HEAD_CLASSES = [
    "com/github/alexthe666/alexsmobs/entity/EntityAnaconda.class",
    "com/github/alexthe666/alexsmobs/entity/EntityBoneSerpent.class",
    "com/github/alexthe666/alexsmobs/entity/EntityCentipedeHead.class",
    "com/github/alexthe666/alexsmobs/entity/EntityVoidWorm.class",
]

PART_CLASSES = [
    ("com/github/alexthe666/alexsmobs/entity/EntityAnacondaPart.class", "pushEntities", "lambda$pushEntities$0"),
    ("com/github/alexthe666/alexsmobs/entity/EntityBoneSerpentPart.class", "pushEntities", "lambda$pushEntities$0"),
    ("com/github/alexthe666/alexsmobs/entity/EntityCentipedeBody.class", "pushEntities", "lambda$pushEntities$0"),
    ("com/github/alexthe666/alexsmobs/entity/EntityVoidWormPart.class", "pushEntities", "lambda$pushEntities$0"),
    ("com/github/alexthe666/alexsmobs/entity/EntityCachalotPart.class", "collideWithNearbyEntities", "lambda$collideWithNearbyEntities$0"),
]

TARGET_CLASSES = [
    "com/github/alexthe666/alexsmobs/world/AMWorldData.class",
    "com/github/alexthe666/alexsmobs/event/ServerEvents.class",
    "com/github/alexthe666/alexsmobs/tileentity/TileEntityLeafcutterAnthill.class",
    "com/github/alexthe666/alexsmobs/citadel/server/entity/pathfinding/raycoms/ChunkCache.class",
    "com/github/alexthe666/alexsmobs/entity/EntityLaviathan.class",
    "com/github/alexthe666/alexsmobs/entity/EntityTasmanianDevil.class",
    *HEAD_CLASSES,
    *[c for c, _, _ in PART_CLASSES],
]

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchAlexsMobsAiFixes {
    private static final String AM_WORLD_DATA = "com/github/alexthe666/alexsmobs/world/AMWorldData";
    private static final String SERVER_EVENTS = "com/github/alexthe666/alexsmobs/event/ServerEvents";
    private static final String ANTHILL = "com/github/alexthe666/alexsmobs/tileentity/TileEntityLeafcutterAnthill";
    private static final String CHUNK_CACHE = "com/github/alexthe666/alexsmobs/citadel/server/entity/pathfinding/raycoms/ChunkCache";
    private static final String LAVIATHAN = "com/github/alexthe666/alexsmobs/entity/EntityLaviathan";
    private static final String TASM_DEVIL = "com/github/alexthe666/alexsmobs/entity/EntityTasmanianDevil";

    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    private static final String LEVEL_CHUNK = "net/minecraft/world/level/chunk/LevelChunk";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String ENTITY = "net/minecraft/world/entity/Entity";
    private static final String RESOURCE_KEY = "net/minecraft/resources/ResourceKey";
    private static final String MTH = "net/minecraft/util/Mth";
    private static final String AABB = "net/minecraft/world/phys/AABB";

    private static final Set<String> HEADS = Set.of(
        "com/github/alexthe666/alexsmobs/entity/EntityAnaconda",
        "com/github/alexthe666/alexsmobs/entity/EntityBoneSerpent",
        "com/github/alexthe666/alexsmobs/entity/EntityCentipedeHead",
        "com/github/alexthe666/alexsmobs/entity/EntityVoidWorm"
    );

    private static final Map<String, String[]> PARTS = Map.of(
        "com/github/alexthe666/alexsmobs/entity/EntityAnacondaPart", new String[]{"pushEntities", "lambda$pushEntities$0"},
        "com/github/alexthe666/alexsmobs/entity/EntityBoneSerpentPart", new String[]{"pushEntities", "lambda$pushEntities$0"},
        "com/github/alexthe666/alexsmobs/entity/EntityCentipedeBody", new String[]{"pushEntities", "lambda$pushEntities$0"},
        "com/github/alexthe666/alexsmobs/entity/EntityVoidWormPart", new String[]{"pushEntities", "lambda$pushEntities$0"},
        "com/github/alexthe666/alexsmobs/entity/EntityCachalotPart", new String[]{"collideWithNearbyEntities", "lambda$collideWithNearbyEntities$0"}
    );

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && (desc == null || desc.equals(mn.desc))) return mn;
        }
        return null;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getPrevious();
        return n;
    }

    private static void verifyClass(byte[] bytes, String name) throws Exception {
        ClassNode check = new ClassNode();
        new ClassReader(bytes).accept(check, ClassReader.EXPAND_FRAMES);
        StringWriter sw = new StringWriter();
        PrintWriter pw = new PrintWriter(sw);
        for (MethodNode mn : check.methods) {
            if (mn.instructions.size() == 0) continue;
            try {
                Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
                analyzer.analyze(check.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        // Also run CheckClassAdapter.verify structure checks without classloading MC classes
        CheckClassAdapter cca = new CheckClassAdapter(new ClassWriter(0), false);
        new ClassReader(bytes).accept(cca, 0);
    }

    // 1. AMWorldData.get(Level) -> null-check overworld + dataMap.put(overworld, data)
    private static boolean patchAMWorldData(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "get", "(L" + LEVEL + ";)L" + AM_WORLD_DATA + ";");
        if (mn == null) throw new IllegalStateException("MISSING AMWorldData.get");

        boolean hasOwNullCheck = false;
        VarInsnNode putKeyInsn = null;
        VarInsnNode overworldStore = null;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && "getLevel".equals(mi.name) && mi.owner.equals("net/minecraft/server/MinecraftServer")) {
                AbstractInsnNode nxt = nextReal(i.getNext());
                if (nxt instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 1) {
                    overworldStore = vi;
                    AbstractInsnNode after = nextReal(nxt.getNext());
                    if (after instanceof VarInsnNode vi2 && vi2.getOpcode() == Opcodes.ALOAD && vi2.var == 1) {
                        AbstractInsnNode br = nextReal(vi2.getNext());
                        if (br != null && br.getOpcode() == Opcodes.IFNONNULL) {
                            hasOwNullCheck = true;
                        }
                    }
                }
            }
            if (i instanceof MethodInsnNode mi && "java/util/Map".equals(mi.owner) && "put".equals(mi.name)) {
                AbstractInsnNode p1 = prevReal(i.getPrevious()); // ALOAD 4
                AbstractInsnNode p2 = p1 != null ? prevReal(p1.getPrevious()) : null; // ALOAD 0 or ALOAD 1
                if (p2 instanceof VarInsnNode vi && (vi.var == 0 || vi.var == 1)) {
                    putKeyInsn = vi;
                }
            }
        }
        if (overworldStore == null || putKeyInsn == null) {
            throw new IllegalStateException("ANCHOR_NOT_FOUND AMWorldData.get ow=" + (overworldStore != null) + " putKey=" + (putKeyInsn != null));
        }
        boolean putKeyFixed = putKeyInsn.var == 1;
        if (hasOwNullCheck && putKeyFixed) return false;
        if (!apply) return true;

        if (!putKeyFixed) {
            putKeyInsn.var = 1;
        }
        if (!hasOwNullCheck) {
            LabelNode haveOw = new LabelNode();
            InsnList ins = new InsnList();
            ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ins.add(new JumpInsnNode(Opcodes.IFNONNULL, haveOw));
            ins.add(new InsnNode(Opcodes.ACONST_NULL));
            ins.add(new InsnNode(Opcodes.ARETURN));
            ins.add(haveOw);
            ins.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{LEVEL, SERVER_LEVEL}, 0, new Object[]{}));
            mn.instructions.insert(overworldStore, ins);
        }
        return true;
    }

    // 2. ServerEvents: onLevelTick (Overworld-only tickPupfish), onPlayerAttackEntityEvent (AABB maxX getZ->getX), onLivingUpdate (Mth.floor)
    private static boolean patchServerEvents(ClassNode cn, boolean apply) {
        boolean changed = false;

        // 2a. onLevelTick
        MethodNode levelTick = findMethod(cn, "onLevelTick", "(L" + LEVEL + ";)V");
        if (levelTick == null) throw new IllegalStateException("MISSING ServerEvents.onLevelTick");
        MethodInsnNode amGet = null;
        JumpInsnNode amRetJump = null;
        for (AbstractInsnNode i = levelTick.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && AM_WORLD_DATA.equals(mi.owner) && "get".equals(mi.name)) {
                amGet = mi;
            }
            if (amGet != null && amRetJump == null && i.getOpcode() == Opcodes.IFNULL && i instanceof JumpInsnNode ji) {
                amRetJump = ji;
            }
        }
        if (amGet == null || amRetJump == null) {
            throw new IllegalStateException("ANCHOR_NOT_FOUND ServerEvents.onLevelTick AMWorldData.get");
        }
        // Check if already gated with Level.OVERWORLD just before ALOAD 1; AMWorldData.get AND RETURN frame is narrowed
        boolean pupfishGated = false;
        AbstractInsnNode aloadBeforeGet = prevReal(amGet.getPrevious());
        if (!(aloadBeforeGet instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1)) {
            throw new IllegalStateException("UNEXPECTED_INSN before AMWorldData.get");
        }
        AbstractInsnNode prevCheck = prevReal(aloadBeforeGet.getPrevious());
        if (prevCheck instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ACMPNE) {
            AbstractInsnNode p2 = prevReal(prevCheck.getPrevious());
            if (p2 instanceof FieldInsnNode fi && LEVEL.equals(fi.owner) && "OVERWORLD".equals(fi.name)) {
                pupfishGated = true;
            }
        }
        LabelNode retLabel = amRetJump.label;
        FrameNode retFrame = null;
        for (AbstractInsnNode n = retLabel.getNext(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn) { retFrame = fn; break; }
            if (n.getOpcode() >= 0) break;
        }
        boolean retFrameClean = retFrame == null || (retFrame.local != null && retFrame.local.size() == 2);
        if (!pupfishGated || !retFrameClean) {
            changed = true;
            if (apply) {
                if (!pupfishGated) {
                    InsnList guard = new InsnList();
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
                    guard.add(new JumpInsnNode(Opcodes.IFNE, retLabel));
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "dimension", "()L" + RESOURCE_KEY + ";", false));
                    guard.add(new FieldInsnNode(Opcodes.GETSTATIC, LEVEL, "OVERWORLD", "L" + RESOURCE_KEY + ";"));
                    guard.add(new JumpInsnNode(Opcodes.IF_ACMPNE, retLabel));
                    levelTick.instructions.insertBefore(aloadBeforeGet, guard);
                }
                if (retFrame != null && !retFrameClean) {
                    retFrame.type = Opcodes.F_NEW;
                    retFrame.local = new ArrayList<>(List.of(SERVER_EVENTS, LEVEL));
                    retFrame.stack = new ArrayList<>();
                }
            }
        }

        // 2b. onPlayerAttackEntityEvent: AABB(x-32, y-32, z-32, z+32 -> x+32, y+32, z+32)
        MethodNode atk = findMethod(cn, "onPlayerAttackEntityEvent", null);
        if (atk == null) throw new IllegalStateException("MISSING ServerEvents.onPlayerAttackEntityEvent");
        MethodInsnNode aabbInit = null;
        for (AbstractInsnNode i = atk.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && AABB.equals(mi.owner) && "<init>".equals(mi.name) && "(DDDDDD)V".equals(mi.desc)) {
                aabbInit = mi;
                break;
            }
        }
        if (aabbInit == null) throw new IllegalStateException("ANCHOR_NOT_FOUND ServerEvents.onPlayerAttackEntityEvent AABB.<init>");
        List<MethodInsnNode> coords = new ArrayList<>();
        AbstractInsnNode cur = aabbInit.getPrevious();
        while (cur != null && coords.size() < 6) {
            if (cur instanceof MethodInsnNode mi && ("getX".equals(mi.name) || "getY".equals(mi.name) || "getZ".equals(mi.name))) {
                coords.add(mi);
            }
            cur = cur.getPrevious();
        }
        Collections.reverse(coords);
        if (coords.size() != 6) throw new IllegalStateException("UNEXPECTED_AABB_COORDS count=" + coords.size());
        MethodInsnNode maxX = coords.get(3);
        if ("getZ".equals(maxX.name)) {
            changed = true;
            if (apply) maxX.name = "getX";
        } else if (!"getX".equals(maxX.name)) {
            throw new IllegalStateException("UNEXPECTED_AABB_MAXX " + maxX.name);
        }

        // 2c. onLivingUpdate: BisonFur BlockPos D2I -> Mth.floor(D)I
        MethodNode liv = findMethod(cn, "onLivingUpdate", null);
        if (liv == null) throw new IllegalStateException("MISSING ServerEvents.onLivingUpdate");
        LdcInsnNode bisonStr = null;
        MethodInsnNode bpInit = null;
        for (AbstractInsnNode i = liv.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof LdcInsnNode l && "BisonFur".equals(l.cst)) bisonStr = l;
            if (bisonStr != null && bpInit == null && i instanceof MethodInsnNode mi && BLOCK_POS.equals(mi.owner) && "<init>".equals(mi.name) && "(III)V".equals(mi.desc)) {
                bpInit = mi;
                break;
            }
        }
        if (bpInit == null) throw new IllegalStateException("ANCHOR_NOT_FOUND ServerEvents.onLivingUpdate BisonFur BlockPos");
        List<AbstractInsnNode> d2is = new ArrayList<>();
        int floors = 0;
        for (AbstractInsnNode i = bpInit.getPrevious(); i != null && i != bisonStr; i = i.getPrevious()) {
            if (i.getOpcode() == Opcodes.D2I) d2is.add(i);
            if (i instanceof MethodInsnNode mi && MTH.equals(mi.owner) && "floor".equals(mi.name) && "(D)I".equals(mi.desc)) floors++;
            if (i instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && BLOCK_POS.equals(ti.desc)) break;
        }
        if (d2is.size() == 3) {
            changed = true;
            if (apply) {
                for (AbstractInsnNode d2i : d2is) {
                    liv.instructions.set(d2i, new MethodInsnNode(Opcodes.INVOKESTATIC, MTH, "floor", "(D)I", false));
                }
            }
        } else if (floors != 3) {
            throw new IllegalStateException("UNEXPECTED_BISONFUR_BLOCKPOS d2i=" + d2is.size() + " floors=" + floors);
        }

        return changed;
    }

    // 3. TileEntityLeafcutterAnthill.shrinkFungus: Math.min(II)I -> Math.max(II)I (2 sites)
    private static boolean patchAnthill(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "shrinkFungus", null);
        if (mn == null) throw new IllegalStateException("MISSING TileEntityLeafcutterAnthill.shrinkFungus");
        List<MethodInsnNode> bad = new ArrayList<>();
        int good = 0;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && "java/lang/Math".equals(mi.owner) && "(II)I".equals(mi.desc)) {
                if ("min".equals(mi.name)) bad.add(mi);
                else if ("max".equals(mi.name)) good++;
            }
        }
        if (bad.size() == 2 && good == 0) {
            if (apply) {
                for (MethodInsnNode mi : bad) mi.name = "max";
            }
            return true;
        }
        if (bad.isEmpty() && good == 2) return false;
        throw new IllegalStateException("UNEXPECTED_ANTHILL_STATE bad=" + bad.size() + " good=" + good);
    }

    // 4. ChunkCache.getTileEntity: null-check chunkArray[cx][cz]
    private static boolean patchChunkCache(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "getTileEntity", null);
        if (mn == null) throw new IllegalStateException("MISSING ChunkCache.getTileEntity");
        AbstractInsnNode aaload = null;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i.getOpcode() == Opcodes.AALOAD) aaload = i;
        }
        if (aaload == null) throw new IllegalStateException("ANCHOR_NOT_FOUND ChunkCache.getTileEntity AALOAD");
        AbstractInsnNode nxt = nextReal(aaload.getNext());
        if (nxt instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 5) {
            return false;
        }
        if (!apply) return true;
        // Remove trailing ALOAD 1; ALOAD 2; INVOKEVIRTUAL LevelChunk.getBlockEntity; ARETURN
        AbstractInsnNode al1 = nextReal(aaload.getNext());
        AbstractInsnNode al2 = al1 != null ? nextReal(al1.getNext()) : null;
        AbstractInsnNode inv = al2 != null ? nextReal(al2.getNext()) : null;
        AbstractInsnNode ret = inv != null ? nextReal(inv.getNext()) : null;
        if (!(al1 instanceof VarInsnNode && al1.getOpcode() == Opcodes.ALOAD
                && al2 instanceof VarInsnNode && al2.getOpcode() == Opcodes.ALOAD
                && inv instanceof MethodInsnNode mi && LEVEL_CHUNK.equals(mi.owner) && "getBlockEntity".equals(mi.name)
                && ret != null && ret.getOpcode() == Opcodes.ARETURN)) {
            throw new IllegalStateException("UNEXPECTED_CHUNKCACHE_TAIL");
        }
        LabelNode ok = new LabelNode();
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ASTORE, 5));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        repl.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
        repl.add(new InsnNode(Opcodes.ACONST_NULL));
        repl.add(new InsnNode(Opcodes.ARETURN));
        repl.add(ok);
        repl.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
            CHUNK_CACHE, BLOCK_POS, "net/minecraft/world/level/chunk/LevelChunk$EntityCreationType",
            Opcodes.INTEGER, Opcodes.INTEGER, LEVEL_CHUNK
        }, 0, new Object[]{}));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.insert(aaload, repl);
        return true;
    }

    // 5. EntityLaviathan.tick: throttle 60x60x60 HEALTHY_MOSQUITOES lure scan to (tickCount & 7) == 0
    private static boolean patchLaviathan(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (mn == null) throw new IllegalStateException("MISSING EntityLaviathan.tick");
        MethodInsnNode lureScan = null;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && "getEntitiesOfClass".equals(mi.name)) {
                lureScan = mi;
                break;
            }
        }
        if (lureScan == null) throw new IllegalStateException("ANCHOR_NOT_FOUND EntityLaviathan lureScan");
        // Walk backwards to `ISTORE 3` right after `isChilling() IFEQ`
        AbstractInsnNode istore3 = null;
        for (AbstractInsnNode i = lureScan.getPrevious(); i != null; i = i.getPrevious()) {
            if (i instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE && vi.var == 3) {
                istore3 = i;
                break;
            }
        }
        if (istore3 == null) throw new IllegalStateException("ANCHOR_NOT_FOUND EntityLaviathan istore3");
        AbstractInsnNode afterIstore3 = nextReal(istore3.getNext());
        if (afterIstore3 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
            AbstractInsnNode f = nextReal(vi.getNext());
            if (f instanceof FieldInsnNode fi && "tickCount".equals(fi.name)) {
                return false; // already patched
            }
        }
        // Find the second `getEntitiesOfClass` (headPart bite scan) and the LabelNode directly before its `aload_0; invokevirtual level()`
        MethodInsnNode headScan = null;
        for (AbstractInsnNode i = lureScan.getNext(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && "getEntitiesOfClass".equals(mi.name)) {
                headScan = mi;
                break;
            }
        }
        if (headScan == null) throw new IllegalStateException("ANCHOR_NOT_FOUND EntityLaviathan headScan");
        // Walk back from headScan to find its FrameNode with locals [LAVIATHAN, FLOAT, INT, INT]
        LabelNode skipLabel = null;
        for (AbstractInsnNode i = headScan.getPrevious(); i != null && i != lureScan; i = i.getPrevious()) {
            if (i instanceof FrameNode fn && fn.local != null && fn.local.size() == 4
                    && Opcodes.INTEGER.equals(fn.local.get(2)) && Opcodes.INTEGER.equals(fn.local.get(3))) {
                AbstractInsnNode p = i.getPrevious();
                while (p != null && !(p instanceof LabelNode)) {
                    if (p.getOpcode() >= 0) break;
                    p = p.getPrevious();
                }
                if (p instanceof LabelNode ln) {
                    skipLabel = ln;
                    break;
                }
            }
        }
        if (skipLabel == null) throw new IllegalStateException("ANCHOR_NOT_FOUND EntityLaviathan skipLabel");
        if (!apply) return true;

        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, LAVIATHAN, "tickCount", "I"));
        guard.add(new IntInsnNode(Opcodes.BIPUSH, 7));
        guard.add(new InsnNode(Opcodes.IAND));
        guard.add(new JumpInsnNode(Opcodes.IFNE, skipLabel));
        mn.instructions.insert(istore3, guard);
        return true;
    }

    // 6. EntityTasmanianDevil.tick: throttle scareMobsTime monster scan to (scareMobsTime % 5) == 0
    private static boolean patchTasmDevil(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (mn == null) throw new IllegalStateException("MISSING EntityTasmanianDevil.tick");
        MethodInsnNode scan = null;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && "getEntitiesOfClass".equals(mi.name)) {
                scan = mi;
                break;
            }
        }
        if (scan == null) throw new IllegalStateException("ANCHOR_NOT_FOUND TasmDevil scan");
        // Find `getfield scareMobsTime; ifle` before scan
        JumpInsnNode ifle = null;
        for (AbstractInsnNode i = scan.getPrevious(); i != null; i = i.getPrevious()) {
            if (i.getOpcode() == Opcodes.IFLE && i instanceof JumpInsnNode ji) {
                AbstractInsnNode p = prevReal(i.getPrevious());
                if (p instanceof FieldInsnNode fi && "scareMobsTime".equals(fi.name)) {
                    ifle = ji;
                    break;
                }
            }
        }
        if (ifle == null) throw new IllegalStateException("ANCHOR_NOT_FOUND TasmDevil scareMobsTime ifle");
        AbstractInsnNode afterIfle = nextReal(ifle.getNext());
        if (afterIfle instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
            AbstractInsnNode f = nextReal(vi.getNext());
            if (f instanceof FieldInsnNode fi && "scareMobsTime".equals(fi.name)) {
                return false; // already patched
            }
        }
        // Find the FrameNode right before `scareMobsTime--` (after the Monster loop)
        FrameNode postLoopFrame = null;
        LabelNode decLabel = null;
        for (AbstractInsnNode i = scan.getNext(); i != null; i = i.getNext()) {
            if (i instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && "scareMobsTime".equals(fi.name)) {
                for (AbstractInsnNode b = i.getPrevious(); b != null && b != scan; b = b.getPrevious()) {
                    if (b instanceof FrameNode fn) {
                        postLoopFrame = fn;
                        AbstractInsnNode p = b.getPrevious();
                        while (p != null && !(p instanceof LabelNode)) {
                            if (p.getOpcode() >= 0) break;
                            p = p.getPrevious();
                        }
                        if (p instanceof LabelNode ln) decLabel = ln;
                        break;
                    }
                }
                break;
            }
        }
        if (postLoopFrame == null || decLabel == null) {
            throw new IllegalStateException("ANCHOR_NOT_FOUND TasmDevil postLoopFrame");
        }
        if (!apply) return true;

        // Narrow postLoopFrame locals to [TASM_DEVIL] (List in local[1] is dead after loop)
        postLoopFrame.type = Opcodes.F_NEW;
        postLoopFrame.local = new ArrayList<>(List.of(TASM_DEVIL));
        postLoopFrame.stack = new ArrayList<>();

        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, TASM_DEVIL, "scareMobsTime", "I"));
        guard.add(new InsnNode(Opcodes.ICONST_5));
        guard.add(new InsnNode(Opcodes.IREM));
        guard.add(new JumpInsnNode(Opcodes.IFNE, decLabel));
        mn.instructions.insert(ifle, guard);
        return true;
    }

    // 7a. Multipart heads pushEntities(): replace list.stream().filter(...).forEach(...) with indexed loop
    private static boolean patchHeadPush(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "pushEntities", "()V");
        if (mn == null) throw new IllegalStateException("MISSING " + cn.name + ".pushEntities");
        AbstractInsnNode streamCall = null;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && "stream".equals(mi.name) && "java/util/Collection".equals(mi.owner)
                    || i instanceof MethodInsnNode mi2 && "stream".equals(mi2.name) && "java/util/List".equals(mi2.owner)) {
                streamCall = i;
                break;
            }
        }
        if (streamCall == null) return false;
        if (!apply) return true;

        AbstractInsnNode aload1 = prevReal(streamCall.getPrevious());
        if (!(aload1 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1)) {
            throw new IllegalStateException("UNEXPECTED_HEAD_PUSH " + cn.name);
        }
        AbstractInsnNode cur = aload1;
        while (cur != null && cur.getOpcode() != Opcodes.RETURN) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            cur = nxt;
        }
        if (cur == null) throw new IllegalStateException("MISSING_RETURN " + cn.name);

        LabelNode loop = new LabelNode();
        LabelNode next = new LabelNode();
        LabelNode end = new LabelNode();
        InsnList repl = new InsnList();
        repl.add(new InsnNode(Opcodes.ICONST_0));
        repl.add(new VarInsnNode(Opcodes.ISTORE, 2));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        repl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        repl.add(new VarInsnNode(Opcodes.ISTORE, 3));
        repl.add(loop);
        repl.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        repl.add(new VarInsnNode(Opcodes.ILOAD, 2));
        repl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        repl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, end));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        repl.add(new VarInsnNode(Opcodes.ILOAD, 2));
        repl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        repl.add(new TypeInsnNode(Opcodes.CHECKCAST, ENTITY));
        repl.add(new VarInsnNode(Opcodes.ASTORE, 4));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "lambda$pushEntities$0", "(L" + ENTITY + ";)Z", false));
        repl.add(new JumpInsnNode(Opcodes.IFEQ, next));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "push", "(L" + ENTITY + ";)V", false));
        repl.add(next);
        repl.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        repl.add(new IincInsnNode(2, 1));
        repl.add(new JumpInsnNode(Opcodes.GOTO, loop));
        repl.add(end);
        repl.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        mn.instructions.insertBefore(cur, repl);
        return true;
    }

    // 7b. Multipart parts pushEntities()/collideWithNearbyEntities(): zero-alloc indexed loop
    private static boolean patchPartPush(ClassNode cn, String methodName, String predName, boolean apply) {
        MethodNode mn = findMethod(cn, methodName, "()V");
        if (mn == null) throw new IllegalStateException("MISSING " + cn.name + "." + methodName);
        AbstractInsnNode streamCall = null;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && "stream".equals(mi.name) && "java/util/List".equals(mi.owner)) {
                streamCall = i;
                break;
            }
        }
        if (streamCall == null) return false;
        if (!apply) return true;

        AbstractInsnNode aload1 = prevReal(streamCall.getPrevious());
        if (!(aload1 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1)) {
            throw new IllegalStateException("UNEXPECTED_PART_PUSH " + cn.name);
        }
        AbstractInsnNode ifNullNode = prevReal(aload1.getPrevious());
        if (!(ifNullNode instanceof JumpInsnNode ifNull && ifNull.getOpcode() == Opcodes.IFNULL)) {
            throw new IllegalStateException("UNEXPECTED_PART_IFNULL " + cn.name);
        }
        LabelNode endLabel = ifNull.label;
        AbstractInsnNode cur = aload1;
        while (cur != null && cur.getOpcode() != Opcodes.RETURN) {
            AbstractInsnNode nxt = cur.getNext();
            if (!(cur instanceof LabelNode)) {
                mn.instructions.remove(cur);
            }
            cur = nxt;
        }
        if (cur == null) throw new IllegalStateException("MISSING_RETURN " + cn.name);

        // Place a single clean F_NEW [this, list, parent] frame at the shared RETURN target
        mn.instructions.insertBefore(cur, new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, "java/util/List", ENTITY}, 0, new Object[]{}));

        LabelNode loop = new LabelNode();
        LabelNode next = new LabelNode();
        InsnList repl = new InsnList();
        repl.add(new InsnNode(Opcodes.ICONST_0));
        repl.add(new VarInsnNode(Opcodes.ISTORE, 3));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        repl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        repl.add(new VarInsnNode(Opcodes.ISTORE, 4));
        repl.add(loop);
        repl.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{cn.name, "java/util/List", ENTITY, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        repl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        repl.add(new VarInsnNode(Opcodes.ILOAD, 4));
        repl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, endLabel));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        repl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        repl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        repl.add(new TypeInsnNode(Opcodes.CHECKCAST, ENTITY));
        repl.add(new VarInsnNode(Opcodes.ASTORE, 5));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, predName, "(L" + ENTITY + ";L" + ENTITY + ";)Z", false));
        repl.add(new JumpInsnNode(Opcodes.IFEQ, next));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "push", "(L" + ENTITY + ";)V", false));
        repl.add(next);
        repl.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{cn.name, "java/util/List", ENTITY, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        repl.add(new IincInsnNode(3, 1));
        repl.add(new JumpInsnNode(Opcodes.GOTO, loop));
        mn.instructions.insert(ifNull, repl);
        return true;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        boolean apply = "apply".equals(mode);
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        Files.createDirectories(outDir);

        int pending = 0;
        int patched = 0;
        int already = 0;

        List<String> targets = new ArrayList<>();
        targets.add(AM_WORLD_DATA);
        targets.add(SERVER_EVENTS);
        targets.add(ANTHILL);
        targets.add(CHUNK_CACHE);
        targets.add(LAVIATHAN);
        targets.add(TASM_DEVIL);
        targets.addAll(new TreeSet<>(HEADS));
        targets.addAll(new TreeSet<>(PARTS.keySet()));

        for (String name : targets) {
            Path inFile = inDir.resolve(name + ".class");
            if (!Files.exists(inFile)) {
                System.err.println("MISSING_CLASS " + name);
                System.exit(2);
            }
            byte[] raw = Files.readAllBytes(inFile);
            ClassNode cn = new ClassNode();
            new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

            boolean changed;
            if (AM_WORLD_DATA.equals(name)) changed = patchAMWorldData(cn, apply);
            else if (SERVER_EVENTS.equals(name)) changed = patchServerEvents(cn, apply);
            else if (ANTHILL.equals(name)) changed = patchAnthill(cn, apply);
            else if (CHUNK_CACHE.equals(name)) changed = patchChunkCache(cn, apply);
            else if (LAVIATHAN.equals(name)) changed = patchLaviathan(cn, apply);
            else if (TASM_DEVIL.equals(name)) changed = patchTasmDevil(cn, apply);
            else if (HEADS.contains(name)) changed = patchHeadPush(cn, apply);
            else if (PARTS.containsKey(name)) {
                String[] spec = PARTS.get(name);
                changed = patchPartPush(cn, spec[0], spec[1], apply);
            } else {
                throw new IllegalStateException("UNKNOWN_TARGET " + name);
            }

            if (!changed) {
                already++;
                continue;
            }
            if (!apply) {
                pending++;
                System.out.println("NEEDS_PATCH " + name);
                continue;
            }
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] out = cw.toByteArray();
            verifyClass(out, name);
            Path outFile = outDir.resolve(name + ".class");
            Files.createDirectories(outFile.getParent());
            Files.write(outFile, out);
            patched++;
            System.out.println("PATCHED " + name);
        }

        if (!apply) {
            if (pending == 0) {
                System.out.println("CHECK_OK already=" + already + " pending=0");
                System.exit(0);
            }
            System.out.println("CHECK_PENDING already=" + already + " pending=" + pending);
            System.exit(1);
        }
        System.out.println("APPLY_OK patched=" + patched + " already=" + already);
        System.exit(0);
    }
}
"""


def compile_helper(td: Path, javac: str, cp: str) -> None:
    src = td / "PatchAlexsMobsAiFixes.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    res = subprocess.run([javac, "-cp", cp, "-d", str(td), str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        print(res.stdout + res.stderr, file=sys.stderr)
        raise RuntimeError(f"javac failed ({res.returncode})")


def run_mode(jar_path: Path, mode: str, td: Path, java: str, cp: str) -> int:
    if not jar_path.is_file():
        print(f"MISSING_JAR {jar_path}", file=sys.stderr)
        return 2
    in_dir = td / f"in_{mode}_{jar_path.stem}"
    out_dir = td / f"out_{mode}_{jar_path.stem}"
    if in_dir.exists():
        shutil.rmtree(in_dir)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    in_dir.mkdir(parents=True)
    out_dir.mkdir(parents=True)

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for tc in TARGET_CLASSES:
            if tc not in names:
                print(f"MISSING_CLASS {tc}", file=sys.stderr)
                return 2
            dst = in_dir / tc
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(zf.read(tc))

    res = subprocess.run(
        [java, "-cp", f"{td}{os.pathsep}{cp}", "PatchAlexsMobsAiFixes", mode, str(in_dir), str(out_dir)],
        capture_output=True, text=True,
    )
    output = (res.stdout + res.stderr).strip()
    if output:
        print(output)
    if res.returncode != 0:
        return res.returncode

    if mode == "apply":
        repls: dict[str, bytes] = {}
        for tc in TARGET_CLASSES:
            p = out_dir / tc
            if p.is_file():
                repls[tc] = p.read_bytes()
        if repls:
            rewrite_jar_atomic(jar_path, repls)
            print(f"WROTE {len(repls)} class(es) -> {jar_path}")
    return 0


def run_self_test(jar_path: Path, td: Path, java: str, cp: str) -> int:
    c1, c2 = td / "c1.jar", td / "c2.jar"
    shutil.copy2(jar_path, c1)
    shutil.copy2(jar_path, c2)

    if run_mode(c1, "apply", td, java, cp) != 0:
        print("SELF_TEST FAIL: APPLY1", file=sys.stderr)
        return 2
    h1 = sha256_file(c1)
    if run_mode(c1, "check", td, java, cp) != 0:
        print("SELF_TEST FAIL: CHECK", file=sys.stderr)
        return 2
    if run_mode(c1, "apply", td, java, cp) != 0 or sha256_file(c1) != h1:
        print("SELF_TEST FAIL: IDEM", file=sys.stderr)
        return 2
    if run_mode(c2, "apply", td, java, cp) != 0 or sha256_file(c2) != h1:
        print("SELF_TEST FAIL: DET", file=sys.stderr)
        return 2

    bad_jij = 0
    with zipfile.ZipFile(c1, "r") as zf:
        if zf.testzip() is not None:
            print("SELF_TEST FAIL: testzip", file=sys.stderr)
            return 2
        for info in zf.infolist():
            if info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                bad_jij += 1
    if bad_jij != 0:
        print(f"SELF_TEST FAIL: BAD_JIJ={bad_jij}", file=sys.stderr)
        return 2

    neg = td / "neg.jar"
    with zipfile.ZipFile(neg, "w") as zf:
        zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
    if run_mode(neg, "check", td, java, cp) != 2:
        print("SELF_TEST FAIL: NEG", file=sys.stderr)
        return 2

    print(f"SELF_TEST PASS: IDEM=True DET=True NEG=True testzip=None bad_jij=0 sha256={h1[:16]}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()

    javac, java = find_java_tools()
    cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="am_ai_fix_") as td_s:
        td = Path(td_s)
        compile_helper(td, javac, cp)
        if args.self_test:
            return run_self_test(args.jar, td, java, cp)
        return run_mode(args.jar, "apply" if args.apply else "check", td, java, cp)


if __name__ == "__main__":
    raise SystemExit(main())
