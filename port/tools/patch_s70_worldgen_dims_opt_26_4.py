#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + lossless JSON/icon optimizer for
Worldgen & Dimension suites (s70-opt-2, MC 26.4 / Java 25).

Complements (does NOT duplicate) the restored #1308 patch scripts
(`patch_opt_worldgen_26_4.py`, `patch_opt_structures_seasons_26_4.py`,
`patch_opt_dimensions_a_26_4.py`, `patch_opt_dimensions_b_26_4.py`,
`patch_opt_alex_naturalist_26_4.py`, `patch_opt_mobs_bosses_26_4.py`,
`patch_opt_tech_extra_26_4.py`, `patch_opt_qol_misc_26_4.py`).

New verified fixes & optimizations:
  1. Abnormals-Suite-26.4.jar (`upgrade_aquatic/.../Thrasher.class`):
     - Eliminates live server WARN `Tried to add entity upgrade_aquatic:thrasher
       but it was marked as removed already` (3x on dedicated server): instead of
       calling `this.discard()` inside `finalizeSpawn` before `NaturalSpawner` adds
       the entity, sets `oalgo$promotedToGreat = true` and returns `spawnData`, then
       discards cleanly at the head of `Thrasher.tick()`.
     - Replaces `new java.util.Random().nextDouble()` in `finalizeSpawn` with
       `serverLevel.getRandom().nextDouble()` (zero allocation per natural spawn).
  2. Aether-Suite-26.4.jar:
     - `AetherFarmBlock.isNearWater`: zero-alloc chunk/section-cached replacement
       for `BlockPos.betweenClosed(pos.offset(-4,0,-4), pos.offset(4,1,4))`
       (skips `hasOnlyAir()` sections, avoids border chunk loads via
       `getChunk(..., ChunkStatus.FULL, false)`, preserves
       `FarmlandWaterManager.hasBlockWaterTicket`).
     - `GlowingSporesItem`: removes leftover debug `System.out.println("a")`.
  3. The_Undergarden-26.4-0.9.9.jar:
     - `DeepsoilFarmlandBlock.isNearWater`: same zero-alloc chunk/section-cached
       replacement (also eliminates the unused `level.getBlockState(pos)` lookup).
  4. Ecologics-NeoFab-26.4-2.8.1.jar:
     - `SurfaceMossBlock.isValidBonemealTarget`: replaces `Direction.stream()` +
       capturing `Predicate` lambda with a zero-alloc loop over cached `oalgo$DIRS`.
     - `ConfigCommon`: drops `IOException.printStackTrace()` inside existing catch.
     - `icon.png`: Lanczos downscale `712x712` -> `256x256` RGBA (-1.68 MiB VRAM).
  5. Lossless strict JSON minification across all 18 Worldgen & Dimension suites:
     - Skips `META-INF/**`, `assets/*/sounds.json` (owned by `s70-ram-4`), JSONC
       files failing strict `json.loads()`, and any JSON containing duplicate keys.
     - Verifies exact round-trip equality (`json.loads(min) == json.loads(orig)`),
       preserving insertion key order, int vs float types, and UTF-8 characters.
     - Only replaces an entry when the minified payload is strictly smaller.

Invariants:
  - OW2 ASM 9.x `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY (never COMPUTE_FRAMES
    or EXPAND_FRAMES); explicit compressed `FrameNode`s on inserted branches.
  - Verified with `CheckClassAdapter` + `Analyzer<BasicVerifier>` + binary unique
    `(name, desc)` field/method scan.
  - Strips `.SF/.RSA/.DSA/.EC` signatures; preserves `ZIP_STORED` on directories and
    `META-INF/jarjar/*.jar` / `META-INF/jars/*.jar`; atomic replace.
  - Strict `--check` (read-only, exit 0 iff already patched, 1 otherwise) and
    idempotent `--apply`.

Usage:
  py -3.14 port/tools/patch_s70_worldgen_dims_opt_26_4.py --check --mods <dir>
  py -3.14 port/tools/patch_s70_worldgen_dims_opt_26_4.py --apply --mods <dir>
"""
from __future__ import annotations

import argparse
import io
import json
import os
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (  # noqa: E402
    atomic_replace,
    find_asm_classpath,
    find_game_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

try:
    from PIL import Image
except ImportError:
    Image = None  # type: ignore[assignment]

TARGET_JARS = (
    "Worldgen-Suite-26.4.jar",
    "Abnormals-Suite-26.4.jar",
    "AdAstra-Suite-26.4.jar",
    "Aether-Suite-26.4.jar",
    "AlexsCaves-Suite-26.4.jar",
    "AlexsMobs-Suite-26.4.jar",
    "arphex-26.4.jar",
    "deeperdarker-neoforge-26.4-1.4.1.jar",
    "DungeonsAndTaverns-Suite-26.4.jar",
    "Ecologics-NeoFab-26.4-2.8.1.jar",
    "eternalstarlight-26.4.jar",
    "GlitchCore-Suite-26.4.jar",
    "macabre-26.4.jar",
    "Moogs-Suite-26.4.jar",
    "the_bumblezone-26.4.jar",
    "The_Undergarden-26.4-0.9.9.jar",
    "TwilightForest-Suite-26.4.jar",
    "Yungs-Suite-26.4.jar",
)

ICON_MAX_DIM = 256
ECOLOGICS_ICON = "icon.png"

ASM_SPECS: dict[str, list[tuple[str, str]]] = {
    "Abnormals-Suite-26.4.jar": [
        ("thrasher", "com/teamabnormals/upgrade_aquatic/common/entity/monster/Thrasher.class"),
    ],
    "Aether-Suite-26.4.jar": [
        ("aether_farm", "com/aetherteam/aether/block/construction/AetherFarmBlock.class"),
        ("glowing_spores", "io/github/razordevs/deep_aether/item/misc/GlowingSporesItem.class"),
    ],
    "The_Undergarden-26.4-0.9.9.jar": [
        ("ug_farmland", "quek/undergarden/block/DeepsoilFarmlandBlock.class"),
    ],
    "Ecologics-NeoFab-26.4-2.8.1.jar": [
        ("eco_moss", "samebutdifferent/ecologics/block/SurfaceMossBlock.class"),
        ("eco_cfg", "samebutdifferent/ecologics/config/ConfigCommon.class"),
    ],
}

MARKERS: dict[str, bytes] = {
    "thrasher": b"oalgo$s70ThrasherFix",
    "aether_farm": b"oalgo$s70FarmWater",
    "glowing_spores": b"oalgo$s70NoDebugPrint",
    "ug_farmland": b"oalgo$s70FarmWater",
    "eco_moss": b"oalgo$s70MossDirs",
    "eco_cfg": b"oalgo$s70NoPst",
}

HELPER_JAVA_SRC = r"""
import net.minecraft.core.BlockPos;
import net.minecraft.tags.FluidTags;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.chunk.ChunkAccess;
import net.minecraft.world.level.chunk.LevelChunkSection;
import net.minecraft.world.level.chunk.status.ChunkStatus;
import net.neoforged.neoforge.common.FarmlandWaterManager;

public final class OalgoS70FarmHelper {
    public static boolean oalgo$isNearWater(LevelReader level, BlockPos pos) {
        int bx = pos.getX();
        int by = pos.getY();
        int bz = pos.getZ();
        int minX = bx - 4;
        int maxX = bx + 4;
        int minZ = bz - 4;
        int maxZ = bz + 4;
        int minChunkX = minX >> 4;
        int maxChunkX = maxX >> 4;
        int minChunkZ = minZ >> 4;
        int maxChunkZ = maxZ >> 4;
        int minSecIdx = level.getSectionIndex(by);
        int maxSecIdx = level.getSectionIndex(by + 1);
        for (int cx = minChunkX; cx <= maxChunkX; cx++) {
            int xStart = Math.max(minX, cx << 4);
            int xEnd = Math.min(maxX, (cx << 4) + 15);
            for (int cz = minChunkZ; cz <= maxChunkZ; cz++) {
                ChunkAccess chunk = level.getChunk(cx, cz, ChunkStatus.FULL, false);
                if (chunk == null) {
                    continue;
                }
                int zStart = Math.max(minZ, cz << 4);
                int zEnd = Math.min(maxZ, (cz << 4) + 15);
                int secCount = chunk.getSectionsCount();
                for (int y = by; y <= by + 1; y++) {
                    int secIdx = (y == by) ? minSecIdx : maxSecIdx;
                    if (secIdx < 0 || secIdx >= secCount) {
                        continue;
                    }
                    LevelChunkSection section = chunk.getSection(secIdx);
                    if (section.hasOnlyAir()) {
                        continue;
                    }
                    int ly = y & 15;
                    for (int x = xStart; x <= xEnd; x++) {
                        int lx = x & 15;
                        for (int z = zStart; z <= zEnd; z++) {
                            if (section.getFluidState(lx, ly, z & 15).is(FluidTags.WATER)) {
                                return true;
                            }
                        }
                    }
                }
            }
        }
        return FarmlandWaterManager.hasBlockWaterTicket(level, pos);
    }
}
"""

TRANSFORMER_JAVA_SRC = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.Set;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchS70WorldgenDims {
    static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name) && (desc == null || desc.equals(f.desc))) return true;
        }
        return false;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && (desc == null || desc.equals(m.desc))) return true;
        }
        return false;
    }

    static void addMarker(ClassNode cn, String name) {
        if (!hasField(cn, name, "Z")) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                name, "Z", null, Integer.valueOf(1)
            ));
        }
    }

    static void verifyUniqueMembers(ClassNode cn) {
        Set<String> fs = new HashSet<>();
        for (FieldNode f : cn.fields) {
            if (!fs.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field in " + cn.name + ": " + f.name + f.desc);
            }
        }
        Set<String> ms = new HashSet<>();
        for (MethodNode m : cn.methods) {
            if (!ms.add(m.name + ":" + m.desc)) {
                throw new IllegalStateException("Duplicate method in " + cn.name + ": " + m.name + m.desc);
            }
        }
    }

    static byte[] writeAndVerify(ClassReader cr, ClassNode cn) throws Exception {
        if (cn.version > Opcodes.V25) {
            throw new IllegalStateException("Class major > 69: " + cn.name + " v=" + cn.version);
        }
        verifyUniqueMembers(cn);
        // HARD INVARIANT: COMPUTE_MAXS ONLY — never COMPUTE_FRAMES or EXPAND_FRAMES!
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        StringWriter sw = new StringWriter();
        ClassReader vcr = new ClassReader(out);
        vcr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        ClassNode vcn = new ClassNode();
        vcr.accept(vcn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : vcn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                analyzer.analyze(vcn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException(
                    "BasicVerifier failed on " + vcn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e
                );
            }
        }
        return out;
    }

    static MethodNode loadHelperMethod(Path helperClass, String targetOwner, String methodName, String desc) throws Exception {
        ClassReader hcr = new ClassReader(Files.readAllBytes(helperClass));
        ClassNode hcn = new ClassNode();
        hcr.accept(hcn, 0);
        for (MethodNode mn : hcn.methods) {
            if (methodName.equals(mn.name) && desc.equals(mn.desc)) {
                MethodNode copy = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    mn.name, mn.desc, mn.signature, mn.exceptions == null ? null : mn.exceptions.toArray(new String[0]));
                mn.accept(copy);
                return copy;
            }
        }
        throw new IllegalStateException("Helper method not found: " + methodName + desc);
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n.getType() == AbstractInsnNode.LABEL || n.getType() == AbstractInsnNode.LINE || n.getType() == AbstractInsnNode.FRAME)) {
            n = n.getNext();
        }
        return n;
    }

    static void patchThrasher(ClassNode cn) {
        if (hasField(cn, "oalgo$s70ThrasherFix", "Z")) return;
        String owner = cn.name;
        if (!hasField(cn, "oalgo$promotedToGreat", "Z")) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
                "oalgo$promotedToGreat", "Z", null, null
            ));
        }

        boolean replacedRand = false;
        boolean replacedDiscard = false;
        boolean patchedTick = false;

        for (MethodNode mn : cn.methods) {
            if ("finalizeSpawn".equals(mn.name) &&
                "(Lnet/minecraft/world/level/ServerLevelAccessor;Lnet/minecraft/world/DifficultyInstance;Lnet/minecraft/world/entity/EntitySpawnReason;Lnet/minecraft/world/entity/SpawnGroupData;)Lnet/minecraft/world/entity/SpawnGroupData;".equals(mn.desc)) {
                // 1) Replace: NEW java/util/Random; DUP; INVOKESPECIAL <init>()V; ASTORE 6; ALOAD 6; INVOKEVIRTUAL Random.nextDouble()D
                //    with:    ALOAD 5; INVOKEVIRTUAL ServerLevel.getRandom()LRandomSource; INVOKEINTERFACE RandomSource.nextDouble()D
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n.getOpcode() == Opcodes.NEW && "java/util/Random".equals(((TypeInsnNode) n).desc)) {
                        AbstractInsnNode n1 = nextReal(n.getNext());
                        AbstractInsnNode n2 = n1 == null ? null : nextReal(n1.getNext());
                        AbstractInsnNode n3 = n2 == null ? null : nextReal(n2.getNext());
                        AbstractInsnNode n4 = n3 == null ? null : nextReal(n3.getNext());
                        AbstractInsnNode n5 = n4 == null ? null : nextReal(n4.getNext());
                        if (n1 != null && n1.getOpcode() == Opcodes.DUP &&
                            n2 != null && n2.getOpcode() == Opcodes.INVOKESPECIAL &&
                            "java/util/Random".equals(((MethodInsnNode) n2).owner) &&
                            "<init>".equals(((MethodInsnNode) n2).name) &&
                            "()V".equals(((MethodInsnNode) n2).desc) &&
                            n3 != null && n3.getOpcode() == Opcodes.ASTORE &&
                            n4 != null && n4.getOpcode() == Opcodes.ALOAD &&
                            ((VarInsnNode) n3).var == ((VarInsnNode) n4).var &&
                            n5 != null && n5.getOpcode() == Opcodes.INVOKEVIRTUAL &&
                            "java/util/Random".equals(((MethodInsnNode) n5).owner) &&
                            "nextDouble".equals(((MethodInsnNode) n5).name) &&
                            "()D".equals(((MethodInsnNode) n5).desc)) {
                            int slot = ((VarInsnNode) n3).var;
                            InsnList rep = new InsnList();
                            rep.add(new VarInsnNode(Opcodes.ALOAD, 5));
                            rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel",
                                "getRandom", "()Lnet/minecraft/util/RandomSource;", false));
                            rep.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/util/RandomSource",
                                "nextDouble", "()D", true));
                            mn.instructions.insertBefore(n, rep);
                            mn.instructions.remove(n);
                            mn.instructions.remove(n1);
                            mn.instructions.remove(n2);
                            mn.instructions.remove(n3);
                            mn.instructions.remove(n4);
                            mn.instructions.remove(n5);
                            if (mn.localVariables != null) {
                                mn.localVariables.removeIf(lv -> lv.index == slot);
                            }
                            replacedRand = true;
                            break;
                        }
                    }
                }
                // 2) Replace ALOAD 0; INVOKEVIRTUAL Thrasher.discard()V with promoted flag + return spawnData
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) n).var == 0) {
                        AbstractInsnNode n1 = nextReal(n.getNext());
                        if (n1 != null && n1.getOpcode() == Opcodes.INVOKEVIRTUAL) {
                            MethodInsnNode mi = (MethodInsnNode) n1;
                            if (owner.equals(mi.owner) && "discard".equals(mi.name) && "()V".equals(mi.desc)) {
                                InsnList rep = new InsnList();
                                rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                                rep.add(new InsnNode(Opcodes.ICONST_1));
                                rep.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$promotedToGreat", "Z"));
                                rep.add(new VarInsnNode(Opcodes.ALOAD, 4));
                                rep.add(new InsnNode(Opcodes.ARETURN));
                                mn.instructions.insertBefore(n, rep);
                                mn.instructions.remove(n);
                                mn.instructions.remove(n1);
                                replacedDiscard = true;
                                break;
                            }
                        }
                    }
                }
            } else if ("tick".equals(mn.name) && "()V".equals(mn.desc)) {
                LabelNode cont = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                guard.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "oalgo$promotedToGreat", "Z"));
                guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
                guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "discard", "()V", false));
                guard.add(new InsnNode(Opcodes.RETURN));
                guard.add(cont);
                guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                mn.instructions.insert(guard);
                patchedTick = true;
            }
        }

        if (!replacedRand || !replacedDiscard || !patchedTick) {
            throw new IllegalStateException(
                "Thrasher precondition failed: rand=" + replacedRand + " discard=" + replacedDiscard + " tick=" + patchedTick
            );
        }
        addMarker(cn, "oalgo$s70ThrasherFix");
    }

    static void patchFarmNearWater(ClassNode cn, Path helperClass) throws Exception {
        if (hasField(cn, "oalgo$s70FarmWater", "Z")) return;
        String desc = "(Lnet/minecraft/world/level/LevelReader;Lnet/minecraft/core/BlockPos;)Z";
        if (!hasMethod(cn, "oalgo$isNearWater", desc)) {
            cn.methods.add(loadHelperMethod(helperClass, cn.name, "oalgo$isNearWater", desc));
        }
        boolean found = false;
        for (MethodNode mn : cn.methods) {
            if ("isNearWater".equals(mn.name) && desc.equals(mn.desc)) {
                mn.instructions.clear();
                if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
                if (mn.localVariables != null) mn.localVariables.clear();
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$isNearWater", desc, false));
                mn.instructions.add(new InsnNode(Opcodes.IRETURN));
                found = true;
                break;
            }
        }
        if (!found) {
            throw new IllegalStateException("isNearWater not found in " + cn.name);
        }
        addMarker(cn, "oalgo$s70FarmWater");
    }

    static void patchGlowingSpores(ClassNode cn) {
        if (hasField(cn, "oalgo$s70NoDebugPrint", "Z")) return;
        int removed = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.GETSTATIC) {
                    FieldInsnNode fi = (FieldInsnNode) n;
                    if ("java/lang/System".equals(fi.owner) && "out".equals(fi.name)) {
                        AbstractInsnNode n1 = nextReal(n.getNext());
                        AbstractInsnNode n2 = n1 == null ? null : nextReal(n1.getNext());
                        if (n1 != null && n1.getOpcode() == Opcodes.LDC && "a".equals(((LdcInsnNode) n1).cst) &&
                            n2 != null && n2.getOpcode() == Opcodes.INVOKEVIRTUAL &&
                            "java/io/PrintStream".equals(((MethodInsnNode) n2).owner) &&
                            "println".equals(((MethodInsnNode) n2).name) &&
                            "(Ljava/lang/String;)V".equals(((MethodInsnNode) n2).desc)) {
                            mn.instructions.remove(n);
                            mn.instructions.remove(n1);
                            mn.instructions.remove(n2);
                            removed++;
                            break;
                        }
                    }
                }
            }
        }
        if (removed == 0) {
            throw new IllegalStateException("Debug println(\"a\") not found in GlowingSporesItem");
        }
        addMarker(cn, "oalgo$s70NoDebugPrint");
    }

    static void patchSurfaceMoss(ClassNode cn) {
        if (hasField(cn, "oalgo$s70MossDirs", "Z")) return;
        String owner = cn.name;
        if (!hasField(cn, "oalgo$DIRS", "[Lnet/minecraft/core/Direction;")) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                "oalgo$DIRS", "[Lnet/minecraft/core/Direction;", null, null
            ));
        }
        boolean initDone = false;
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name) && "()V".equals(mn.desc)) {
                InsnList init = new InsnList();
                init.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/Direction",
                    "values", "()[Lnet/minecraft/core/Direction;", false));
                init.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$DIRS", "[Lnet/minecraft/core/Direction;"));
                mn.instructions.insert(init);
                initDone = true;
                break;
            }
        }
        if (!initDone) {
            MethodNode clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/Direction",
                "values", "()[Lnet/minecraft/core/Direction;", false));
            clinit.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$DIRS", "[Lnet/minecraft/core/Direction;"));
            clinit.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(clinit);
        }

        boolean found = false;
        for (MethodNode mn : cn.methods) {
            if ("isValidBonemealTarget".equals(mn.name) &&
                "(Lnet/minecraft/world/level/LevelReader;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/block/BonemealSource;)Z".equals(mn.desc)) {
                mn.instructions.clear();
                if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
                if (mn.localVariables != null) mn.localVariables.clear();
                LabelNode loop = new LabelNode();
                LabelNode next = new LabelNode();
                LabelNode retFalse = new LabelNode();
                InsnList ins = mn.instructions;
                ins.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$DIRS", "[Lnet/minecraft/core/Direction;"));
                ins.add(new VarInsnNode(Opcodes.ASTORE, 5));
                ins.add(new InsnNode(Opcodes.ICONST_0));
                ins.add(new VarInsnNode(Opcodes.ISTORE, 6));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
                ins.add(new InsnNode(Opcodes.ARRAYLENGTH));
                ins.add(new VarInsnNode(Opcodes.ISTORE, 7));
                ins.add(loop);
                ins.add(new FrameNode(Opcodes.F_APPEND, 3, new Object[]{"[Lnet/minecraft/core/Direction;", Opcodes.INTEGER, Opcodes.INTEGER}, 0, null));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 6));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 7));
                ins.add(new JumpInsnNode(Opcodes.IF_ICMPGE, retFalse));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ins.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "spreader", "Lnet/minecraft/world/level/block/MultifaceSpreader;"));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 6));
                ins.add(new InsnNode(Opcodes.AALOAD));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/Direction", "getOpposite",
                    "()Lnet/minecraft/core/Direction;", false));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/MultifaceSpreader",
                    "canSpreadInAnyDirection",
                    "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;)Z",
                    false));
                ins.add(new JumpInsnNode(Opcodes.IFEQ, next));
                ins.add(new InsnNode(Opcodes.ICONST_1));
                ins.add(new InsnNode(Opcodes.IRETURN));
                ins.add(next);
                ins.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                ins.add(new IincInsnNode(6, 1));
                ins.add(new JumpInsnNode(Opcodes.GOTO, loop));
                ins.add(retFalse);
                ins.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                ins.add(new InsnNode(Opcodes.ICONST_0));
                ins.add(new InsnNode(Opcodes.IRETURN));
                found = true;
                break;
            }
        }
        if (!found) {
            throw new IllegalStateException("isValidBonemealTarget not found in " + owner);
        }
        addMarker(cn, "oalgo$s70MossDirs");
    }

    static void patchEcoCfg(ClassNode cn) {
        if (hasField(cn, "oalgo$s70NoPst", "Z")) return;
        int replaced = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.INVOKEVIRTUAL) {
                    MethodInsnNode mi = (MethodInsnNode) n;
                    if ("printStackTrace".equals(mi.name) && "()V".equals(mi.desc)) {
                        mn.instructions.set(n, new InsnNode(Opcodes.POP));
                        replaced++;
                    }
                }
            }
        }
        if (replaced == 0) {
            throw new IllegalStateException("printStackTrace not found in ConfigCommon");
        }
        addMarker(cn, "oalgo$s70NoPst");
    }

    public static void main(String[] args) throws Exception {
        String key = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);
        Path helperPath = Path.of(args[3]);

        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        switch (key) {
            case "thrasher":
                patchThrasher(cn);
                break;
            case "aether_farm":
            case "ug_farmland":
                patchFarmNearWater(cn, helperPath);
                break;
            case "glowing_spores":
                patchGlowingSpores(cn);
                break;
            case "eco_moss":
                patchSurfaceMoss(cn);
                break;
            case "eco_cfg":
                patchEcoCfg(cn);
                break;
            default:
                throw new IllegalArgumentException("Unknown target key: " + key);
        }

        byte[] out = writeAndVerify(cr, cn);
        Files.write(outPath, out);
    }
}
"""


def _png_dims(data: bytes) -> tuple[int, int] | None:
    if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
        return struct.unpack(">II", data[16:24])
    return None


def _is_minifiable_json_path(name: str) -> bool:
    if not name.endswith(".json"):
        return False
    low = name.lower()
    if low.startswith("meta-inf/"):
        return False
    if low.startswith("assets/") and low.endswith("/sounds.json"):
        # Owned by s70-ram-4 (patch_s70_ogg_streaming_26_4.py) — zero conflict.
        return False
    if low.startswith("data/crimson_curse/predicate/oalgo_") and low.endswith(".json"):
        # Exact byte-checked by patch_swarm_v21_crimson_curse_tick_perf_26_4.py (#295).
        return False
    if low == "twilightforest_portal_fix.mixins.json":
        # Exact byte-checked by patch_swarm_p3p_tf_portal_fluid_tick_26_4.py (#129).
        return False
    return True


def _no_dup_pairs_hook(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for k, v in pairs:
        if k in obj:
            raise ValueError(f"Duplicate JSON key: {k}")
        obj[k] = v
    return obj


def _try_minify_json(raw: bytes) -> bytes | None:
    """Return strictly smaller losslessly minified UTF-8 JSON bytes, or None."""
    # Quick byte-level skip: if there is no ASCII whitespace between tokens, unlikely to shrink.
    if len(raw) < 16:
        return None
    if not any(b in raw for b in (b"\n", b"\r", b"\t", b": ", b", ", b"  ")):
        return None
    try:
        text = raw.decode("utf-8")
        obj = json.loads(text, object_pairs_hook=_no_dup_pairs_hook)
        minified = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(minified) >= len(raw):
            return None
        # Round-trip semantic equality (also rejects any accidental float/type drift).
        if json.loads(minified.decode("utf-8"), object_pairs_hook=_no_dup_pairs_hook) != obj:
            return None
        return minified
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return None


def _downscale_icon_if_needed(raw: bytes, max_dim: int = ICON_MAX_DIM) -> bytes | None:
    dims = _png_dims(raw)
    if dims is None:
        return None
    w, h = dims
    if max(w, h) <= max_dim:
        return None
    if Image is None:
        raise RuntimeError("Pillow is required to downscale Ecologics icon.png")
    img = Image.open(io.BytesIO(raw)).convert("RGBA")
    if w >= h:
        nw = max_dim
        nh = max(1, round(h * max_dim / w))
    else:
        nh = max_dim
        nw = max(1, round(w * max_dim / h))
    # Premultiplied-alpha Lanczos resize avoids dark fringes around transparent edges.
    r, g, b, a = img.split()
    import numpy as np  # noqa: PLC0415
    af = np.asarray(a, dtype=np.float32) / 255.0
    rgb = np.stack([np.asarray(ch, dtype=np.float32) for ch in (r, g, b)], axis=-1)
    pre = np.concatenate([rgb * af[..., None], af[..., None] * 255.0], axis=-1)
    resized_pre = np.asarray(
        Image.fromarray(np.clip(np.round(pre), 0, 255).astype(np.uint8), mode="RGBA").resize(
            (nw, nh), resample=Image.Resampling.LANCZOS
        ),
        dtype=np.float32,
    )
    out_a = resized_pre[..., 3] / 255.0
    out_rgb = np.where(out_a[..., None] > 1e-4, resized_pre[..., :3] / np.maximum(out_a[..., None], 1e-4), 0.0)
    out_rgba = np.concatenate([out_rgb, resized_pre[..., 3:4]], axis=-1)
    out_img = Image.fromarray(np.clip(np.round(out_rgba), 0, 255).astype(np.uint8), mode="RGBA")
    buf = io.BytesIO()
    out_img.save(buf, format="PNG", optimize=True, compress_level=9)
    return buf.getvalue()


def _is_stored_entry(info: zipfile.ZipInfo) -> bool:
    low = info.filename.lower()
    if info.is_dir():
        return True
    if low.startswith(("meta-inf/jarjar/", "meta-inf/jars/")) and low.endswith(".jar"):
        return True
    return info.compress_type == zipfile.ZIP_STORED


def _check_jar(jar_path: Path) -> tuple[bool, list[str]]:
    issues: list[str] = []
    if not jar_path.is_file():
        return False, [f"MISSING_JAR:{jar_path.name}"]
    specs = ASM_SPECS.get(jar_path.name, [])
    with zipfile.ZipFile(jar_path, "r") as zf:
        infos = zf.infolist()
        names = {i.filename for i in infos}
        for info in infos:
            fn = info.filename
            if is_signature_entry(fn):
                issues.append(f"SIG:{fn}")
            if fn.lower().startswith(("meta-inf/jarjar/", "meta-inf/jars/")) and fn.lower().endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    issues.append(f"DEFLATED_JIJ:{fn}")
        for key, cls in specs:
            if cls not in names:
                issues.append(f"MISSING_CLASS:{cls}")
                continue
            if MARKERS[key] not in zf.read(cls):
                issues.append(f"ASM_PENDING:{key}")
        if jar_path.name == "Ecologics-NeoFab-26.4-2.8.1.jar" and ECOLOGICS_ICON in names:
            dims = _png_dims(zf.read(ECOLOGICS_ICON))
            if dims and max(dims) > ICON_MAX_DIM:
                issues.append(f"ICON_PENDING:{ECOLOGICS_ICON}({dims[0]}x{dims[1]})")
        unmin_cnt = 0
        unmin_saved = 0
        for info in infos:
            if info.is_dir() or not _is_minifiable_json_path(info.filename):
                continue
            raw = zf.read(info.filename)
            mini = _try_minify_json(raw)
            if mini is not None:
                unmin_cnt += 1
                unmin_saved += len(raw) - len(mini)
        if unmin_cnt > 0:
            issues.append(f"JSON_MINIFY_PENDING:{unmin_cnt}_files(-{unmin_saved}B_raw)")
    return (len(issues) == 0), issues


def _compile_tools(work_dir: Path, asm_dir: Path | None) -> tuple[str, str, Path]:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    game_cp = find_game_classpath()
    helper_java = work_dir / "OalgoS70FarmHelper.java"
    helper_cls = work_dir / "OalgoS70FarmHelper.class"
    helper_java.write_text(HELPER_JAVA_SRC, encoding="utf-8")
    subprocess.run(
        [javac, "--release", "25", "-cp", game_cp, "-d", str(work_dir), str(helper_java)],
        check=True,
    )
    tf_java = work_dir / "PatchS70WorldgenDims.java"
    tf_java.write_text(TRANSFORMER_JAVA_SRC, encoding="utf-8")
    subprocess.run(
        [javac, "--release", "25", "-cp", asm_cp, "-d", str(work_dir), str(tf_java)],
        check=True,
    )
    cp = str(work_dir) + os.pathsep + asm_cp
    return java, cp, helper_cls


def _apply_jar(jar_path: Path, java: str | None, cp: str | None, helper_cls: Path | None, work_dir: Path) -> dict[str, Any]:
    replacements: dict[str, bytes] = {}
    specs = ASM_SPECS.get(jar_path.name, [])
    asm_applied: list[str] = []
    json_count = 0
    json_raw_saved = 0
    icon_saved = 0
    sigs_dropped = 0

    with zipfile.ZipFile(jar_path, "r") as zf:
        infos = zf.infolist()
        names = {i.filename for i in infos}
        for key, cls in specs:
            if cls not in names:
                continue
            raw = zf.read(cls)
            if MARKERS[key] in raw:
                continue
            assert java and cp and helper_cls
            in_p = work_dir / f"{jar_path.stem}_{key}_in.class"
            out_p = work_dir / f"{jar_path.stem}_{key}_out.class"
            in_p.write_bytes(raw)
            subprocess.run(
                [java, "-cp", cp, "PatchS70WorldgenDims", key, str(in_p), str(out_p), str(helper_cls)],
                check=True,
            )
            replacements[cls] = out_p.read_bytes()
            asm_applied.append(key)

        if jar_path.name == "Ecologics-NeoFab-26.4-2.8.1.jar" and ECOLOGICS_ICON in names:
            raw_icon = zf.read(ECOLOGICS_ICON)
            shrunk = _downscale_icon_if_needed(raw_icon)
            if shrunk is not None:
                replacements[ECOLOGICS_ICON] = shrunk
                icon_saved = len(raw_icon) - len(shrunk)

        for info in infos:
            fn = info.filename
            if is_signature_entry(fn):
                sigs_dropped += 1
                continue
            if info.is_dir() or not _is_minifiable_json_path(fn):
                continue
            raw = zf.read(fn)
            mini = _try_minify_json(raw)
            if mini is not None:
                replacements[fn] = mini
                json_count += 1
                json_raw_saved += len(raw) - len(mini)

    if not replacements and sigs_dropped == 0:
        return {"jar": jar_path.name, "changed": False}

    before_size = jar_path.stat().st_size
    tmp_path = jar_path.with_name(jar_path.name + ".s70_tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                fn = info.filename
                if is_signature_entry(fn):
                    continue
                if fn in seen:
                    raise ValueError(f"Duplicate ZIP entry in {jar_path.name}: {fn}")
                seen.add(fn)
                data = replacements.get(fn)
                if data is None:
                    data = zin.read(fn)
                out_zi = zipfile.ZipInfo(fn, date_time=info.date_time)
                out_zi.external_attr = info.external_attr
                out_zi.internal_attr = info.internal_attr
                out_zi.create_system = info.create_system
                out_zi.comment = info.comment
                out_zi.extra = b""
                if _is_stored_entry(info):
                    out_zi.compress_type = zipfile.ZIP_STORED
                    out_zi.file_size = len(data)
                    out_zi.compress_size = len(data)
                    out_zi.CRC = zlib.crc32(data) & 0xFFFFFFFF
                    zout.writestr(out_zi, data, compress_type=zipfile.ZIP_STORED)
                else:
                    out_zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_zi, data, compress_type=zipfile.ZIP_DEFLATED)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            tmp_path.unlink()
        raise

    after_size = jar_path.stat().st_size
    return {
        "jar": jar_path.name,
        "changed": True,
        "asm": asm_applied,
        "json_minified": json_count,
        "json_raw_saved_bytes": json_raw_saved,
        "icon_saved_bytes": icon_saved,
        "before_size": before_size,
        "after_size": after_size,
        "sha256": sha256_file(jar_path),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="s70-opt-2 Worldgen & Dimension Suites optimizer (MC 26.4 / Java 25)")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--mods", type=Path, help="Directory containing target suite JARs")
    src.add_argument("--jar", type=Path, help="Single target JAR path")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Read-only check (exit 0 iff already patched)")
    mode.add_argument("--apply", action="store_true", help="Apply patches idempotently")
    ap.add_argument("--asm-dir", type=Path, default=None, help="Optional OW2 ASM 9 JAR directory")
    args = ap.parse_args()

    if args.jar:
        targets = [args.jar.resolve()]
    else:
        mods_dir = args.mods.resolve()
        if not mods_dir.is_dir():
            print(f"ERROR: mods dir not found: {mods_dir}", file=sys.stderr)
            return 2
        targets = [mods_dir / jn for jn in TARGET_JARS if (mods_dir / jn).is_file()]
        if not targets:
            print(f"ERROR: no target JARs found in {mods_dir}", file=sys.stderr)
            return 2

    if args.check:
        all_ok = True
        for jp in targets:
            ok, issues = _check_jar(jp)
            if ok:
                print(f"CHECK OK {jp.name}")
            else:
                print(f"CHECK PENDING {jp.name}: {', '.join(issues)}")
                all_ok = False
        return 0 if all_ok else 1

    need_asm = False
    for jp in targets:
        specs = ASM_SPECS.get(jp.name, [])
        if specs:
            with zipfile.ZipFile(jp, "r") as zf:
                names = set(zf.namelist())
                for key, cls in specs:
                    if cls in names and MARKERS[key] not in zf.read(cls):
                        need_asm = True
                        break

    total_json = 0
    total_raw_saved = 0
    with tempfile.TemporaryDirectory(prefix="oalgo_s70_wgdims_") as td:
        tdir = Path(td)
        java = cp = helper_cls = None
        if need_asm:
            java, cp, helper_cls = _compile_tools(tdir, args.asm_dir)
        for jp in targets:
            res = _apply_jar(jp, java, cp, helper_cls, tdir)
            if not res["changed"]:
                print(f"ALREADY_PATCHED {jp.name}")
            else:
                total_json += res["json_minified"]
                total_raw_saved += res["json_raw_saved_bytes"]
                delta = res["after_size"] - res["before_size"]
                print(
                    f"APPLIED {jp.name}: asm={res['asm']} json={res['json_minified']} "
                    f"(raw=-{res['json_raw_saved_bytes']}B) icon_saved={res['icon_saved_bytes']}B "
                    f"size={res['before_size']}->{res['after_size']} ({delta:+d}B) sha256={res['sha256']}"
                )
    print(f"SUMMARY: targets={len(targets)} json_minified={total_json} json_raw_saved={total_raw_saved}B")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
