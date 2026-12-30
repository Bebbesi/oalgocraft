#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for AE2-Suite-26.4.jar.

Fixes unguarded per-tick 343-block (7x7x7) chunk-loading scan in
`com.gali.applied_extended_crafting.blockentity.FluxCrafterPatternProviderBlockEntity`:

1. Adds two transient synthetic fields (`oalgo$cachedAlternators`,
   `oalgo$alternatorsCacheTick`) caching the resolved `FluxAlternatorTileEntity`
   list for 20 ticks (`1s`) instead of rescanning 343 blocks every server tick.
2. Replaces `BlockPos.betweenClosedStream(...)` inside `getAlternators()` with an
   allocation-free `BlockPos.MutableBlockPos` triple loop guarded by
   `level.isLoaded(cursor)` BEFORE `level.getBlockEntity(cursor)` (preventing
   chunk-border forced chunk loads) and `!alternator.isRemoved()`.
3. Adds a defensive `if (!level.isLoaded(checkPos)) return;` guard at the head of
   `lambda$getAlternators$0` as well.

ASM & JAR invariants enforced:
  - `ClassReader.accept(cn, 0)` (never `EXPAND_FRAMES`).
  - `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY (never `COMPUTE_FRAMES`).
  - Explicit verified `StackMapTable` frames (`CheckClassAdapter` + `BasicVerifier`).
  - Preserves `ZIP_STORED` on `META-INF/jarjar/*.jar` and directories; strips
    `.SF/.RSA/.DSA/.EC` signature entries; atomic replacement + ZIP integrity check.

Usage:
  python port/tools/patch_ae2_fluxcrafter_alternator_cache_26_4.py --check <jar_or_dir> [--asm-dir <path>]
  python port/tools/patch_ae2_fluxcrafter_alternator_cache_26_4.py --apply <jar_or_dir> [--asm-dir <path>]
Exit code: 0 patched / already applied, 1 pending (--check), 2 error.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

TARGET_JAR_NAME = "AE2-Suite-26.4.jar"
TARGET_CLASS = "com/gali/applied_extended_crafting/blockentity/FluxCrafterPatternProviderBlockEntity.class"

JAVA_PATCHER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchAe2FluxCrafterCache {
    static final String OWNER =
        "com/gali/applied_extended_crafting/blockentity/FluxCrafterPatternProviderBlockEntity";
    static final String CACHE_LIST_FIELD = "oalgo$cachedAlternators";
    static final String CACHE_TICK_FIELD = "oalgo$alternatorsCacheTick";

    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String MUTABLE_POS = "net/minecraft/core/BlockPos$MutableBlockPos";
    static final String BLOCK_ENTITY = "net/minecraft/world/level/block/entity/BlockEntity";
    static final String ALTERNATOR = "com/blakebr0/extendedcrafting/tileentity/FluxAlternatorTileEntity";
    static final String C_ENERGY = "com/blakebr0/cucumber/energy/CEnergyStorage";

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: PatchAe2FluxCrafterCache <check|apply> <in.class> <out.class>");
            System.exit(2);
        }
        String mode = args[0];
        boolean apply = "apply".equals(mode);
        if (!apply && !"check".equals(mode)) {
            System.err.println("Invalid mode: " + mode);
            System.exit(2);
        }
        byte[] raw = Files.readAllBytes(Path.of(args[1]));
        byte[] out = transform(raw);
        if (out == null) {
            System.out.println("ASM_AE2_FLUXCRAFTER mode=" + mode + " patched=0 already=1");
            System.exit(0);
        }
        verifyClassBytes(out);
        if (apply) {
            Files.write(Path.of(args[2]), out);
        }
        System.out.println("ASM_AE2_FLUXCRAFTER mode=" + mode + " patched=1 already=0");
        if (!apply) {
            System.exit(1);
        }
    }

    static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name) && desc.equals(f.desc)) return true;
        }
        return false;
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static AbstractInsnNode firstReal(InsnList il) {
        AbstractInsnNode n = il.getFirst();
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode p = n == null ? null : n.getNext();
        while (p != null && p.getOpcode() < 0) p = p.getNext();
        return p;
    }

    static boolean isLambdaGuarded(MethodNode mn) {
        AbstractInsnNode n0 = firstReal(mn.instructions);
        if (!(n0 instanceof VarInsnNode v0) || v0.getOpcode() != Opcodes.ALOAD || v0.var != 0) return false;
        AbstractInsnNode n1 = nextReal(n0);
        if (!(n1 instanceof VarInsnNode v1) || v1.getOpcode() != Opcodes.ALOAD || v1.var != 2) return false;
        AbstractInsnNode n2 = nextReal(n1);
        return n2 instanceof MethodInsnNode mi
            && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
            && LEVEL.equals(mi.owner)
            && "isLoaded".equals(mi.name)
            && ("(L" + BLOCK_POS + ";)Z").equals(mi.desc);
    }

    static byte[] transform(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        // HARD INVARIANT: read with 0 (never EXPAND_FRAMES)
        cr.accept(cn, 0);
        if ((cn.version & 0xFFFF) > 69) {
            throw new IllegalStateException("Class major > 69: " + (cn.version & 0xFFFF));
        }

        boolean hasList = hasField(cn, CACHE_LIST_FIELD, "Ljava/util/List;");
        boolean hasTick = hasField(cn, CACHE_TICK_FIELD, "J");
        MethodNode getAlt = reqMethod(cn, "getAlternators", "()Ljava/util/List;");
        MethodNode lambda = reqMethod(
            cn,
            "lambda$getAlternators$0",
            "(L" + LEVEL + ";Ljava/util/List;L" + BLOCK_POS + ";)V"
        );

        boolean lambdaOk = isLambdaGuarded(lambda);
        if (hasList && hasTick && lambdaOk) {
            return null; // Already patched (idempotent)
        }

        if (!hasList) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT | Opcodes.ACC_SYNTHETIC,
                CACHE_LIST_FIELD,
                "Ljava/util/List;",
                null,
                null
            ));
        }
        if (!hasTick) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT | Opcodes.ACC_SYNTHETIC,
                CACHE_TICK_FIELD,
                "J",
                null,
                null
            ));
        }

        if (!hasList || !hasTick) {
            rewriteGetAlternators(getAlt);
        }
        if (!lambdaOk) {
            guardLambda(lambda);
        }

        // HARD INVARIANT: COMPUTE_MAXS ONLY (never COMPUTE_FRAMES)
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    /**
     * Rewrites getAlternators() with a 20-tick cache and an allocation-free
     * BlockPos.MutableBlockPos 7x7x7 scan guarded by level.isLoaded(cursor) and
     * !alternator.isRemoved().
     *
     * Local slots:
     *   0: this (OWNER)
     *   1: level (Level)
     *   2..3: now (long)
     *   4: cached (List) / alternators (ArrayList)
     *   5..6: age (long) [cache-hit block only]
     *   -- scan block --
     *   5: origin (BlockPos)
     *   6: ox (int)
     *   7: oy (int)
     *   8: oz (int)
     *   9: cursor (BlockPos$MutableBlockPos)
     *   10: dx (int)
     *   11: dy (int)
     *   12: dz (int)
     *   13: tile (BlockEntity)
     *   14: alternator (FluxAlternatorTileEntity)
     */
    static void rewriteGetAlternators(MethodNode mn) {
        InsnList il = new InsnList();
        LabelNode lStart = new LabelNode();
        LabelNode lRetEmpty = new LabelNode();
        LabelNode lScan = new LabelNode();
        LabelNode lDxLoop = new LabelNode();
        LabelNode lDyLoop = new LabelNode();
        LabelNode lDzLoop = new LabelNode();
        LabelNode lDzNext = new LabelNode();
        LabelNode lDyNext = new LabelNode();
        LabelNode lDxNext = new LabelNode();
        LabelNode lDone = new LabelNode();
        LabelNode lEnd = new LabelNode();

        il.add(lStart);
        // Level level = this.getLevel();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "getLevel", "()L" + LEVEL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        // if (level == null || this.processingPowerRate <= 0) return Collections.emptyList();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRetEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "processingPowerRate", "I"));
        il.add(new JumpInsnNode(Opcodes.IFLE, lRetEmpty));

        // long now = level.getGameTime();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getGameTime", "()J", false));
        il.add(new VarInsnNode(Opcodes.LSTORE, 2));

        // List cached = this.oalgo$cachedAlternators;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, CACHE_LIST_FIELD, "Ljava/util/List;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lScan));

        // long age = now - this.oalgo$alternatorsCacheTick;
        il.add(new VarInsnNode(Opcodes.LLOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, CACHE_TICK_FIELD, "J"));
        il.add(new InsnNode(Opcodes.LSUB));
        il.add(new VarInsnNode(Opcodes.LSTORE, 5));
        // if (age >= 0L && age < 20L) return cached;
        il.add(new VarInsnNode(Opcodes.LLOAD, 5));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFLT, lScan));
        il.add(new VarInsnNode(Opcodes.LLOAD, 5));
        il.add(new LdcInsnNode(Long.valueOf(20L)));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFGE, lScan));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new InsnNode(Opcodes.ARETURN));

        // lRetEmpty: return Collections.emptyList();
        il.add(lRetEmpty);
        il.add(new FrameNode(
            Opcodes.F_FULL,
            2, new Object[]{OWNER, LEVEL},
            0, new Object[0]
        ));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        // lScan:
        il.add(lScan);
        il.add(new FrameNode(
            Opcodes.F_FULL,
            3, new Object[]{OWNER, LEVEL, Opcodes.LONG},
            0, new Object[0]
        ));
        // ArrayList alternators = new ArrayList();
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // BlockPos origin = this.getBlockPos();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "getBlockPos", "()L" + BLOCK_POS + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        // int ox = origin.getX(), oy = origin.getY(), oz = origin.getZ();
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));

        // MutableBlockPos cursor = new MutableBlockPos();
        il.add(new TypeInsnNode(Opcodes.NEW, MUTABLE_POS));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MUTABLE_POS, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));

        Object[] dxLocals = new Object[]{
            OWNER, LEVEL, Opcodes.LONG, "java/util/ArrayList", BLOCK_POS,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MUTABLE_POS,
            Opcodes.INTEGER
        };
        Object[] dyLocals = new Object[]{
            OWNER, LEVEL, Opcodes.LONG, "java/util/ArrayList", BLOCK_POS,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MUTABLE_POS,
            Opcodes.INTEGER, Opcodes.INTEGER
        };
        Object[] dzLocals = new Object[]{
            OWNER, LEVEL, Opcodes.LONG, "java/util/ArrayList", BLOCK_POS,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MUTABLE_POS,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
        };

        // for (int dx = -3; dx <= 3; dx++)
        il.add(new IntInsnNode(Opcodes.BIPUSH, -3));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));
        il.add(lDxLoop);
        il.add(new FrameNode(Opcodes.F_FULL, dxLocals.length, dxLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lDone));

        // for (int dy = -3; dy <= 3; dy++)
        il.add(new IntInsnNode(Opcodes.BIPUSH, -3));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));
        il.add(lDyLoop);
        il.add(new FrameNode(Opcodes.F_FULL, dyLocals.length, dyLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lDxNext));

        // for (int dz = -3; dz <= 3; dz++)
        il.add(new IntInsnNode(Opcodes.BIPUSH, -3));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));
        il.add(lDzLoop);
        il.add(new FrameNode(Opcodes.F_FULL, dzLocals.length, dzLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lDyNext));

        // cursor.set(ox + dx, oy + dy, oz + dz);
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUTABLE_POS, "set", "(III)L" + MUTABLE_POS + ";", false));
        il.add(new InsnNode(Opcodes.POP));

        // if (!level.isLoaded(cursor)) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDzNext));

        // BlockEntity tile = level.getBlockEntity(cursor);
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockEntity", "(L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 13));

        // if (tile instanceof FluxAlternatorTileEntity alt && !alt.isRemoved() && alt.getEnergy().getAmountAsInt() > 0)
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, ALTERNATOR));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDzNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ALTERNATOR));
        il.add(new VarInsnNode(Opcodes.ASTORE, 14));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALTERNATOR, "isRemoved", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lDzNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALTERNATOR, "getEnergy", "()L" + C_ENERGY + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, C_ENERGY, "getAmountAsInt", "()I", false));
        il.add(new JumpInsnNode(Opcodes.IFLE, lDzNext));

        // alternators.add(alt);
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));

        // lDzNext: dz++; goto lDzLoop;
        il.add(lDzNext);
        il.add(new FrameNode(Opcodes.F_FULL, dzLocals.length, dzLocals, 0, new Object[0]));
        il.add(new IincInsnNode(12, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lDzLoop));

        // lDyNext: dy++; goto lDyLoop;
        il.add(lDyNext);
        il.add(new FrameNode(Opcodes.F_FULL, dyLocals.length, dyLocals, 0, new Object[0]));
        il.add(new IincInsnNode(11, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lDyLoop));

        // lDxNext: dx++; goto lDxLoop;
        il.add(lDxNext);
        il.add(new FrameNode(Opcodes.F_FULL, dxLocals.length, dxLocals, 0, new Object[0]));
        il.add(new IincInsnNode(10, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lDxLoop));

        // lDone: cache result & return
        il.add(lDone);
        il.add(new FrameNode(
            Opcodes.F_FULL,
            9,
            new Object[]{
                OWNER, LEVEL, Opcodes.LONG, "java/util/ArrayList", BLOCK_POS,
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MUTABLE_POS
            },
            0, new Object[0]
        ));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, CACHE_LIST_FIELD, "Ljava/util/List;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.LLOAD, 2));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, CACHE_TICK_FIELD, "J"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lEnd);

        mn.instructions.clear();
        mn.instructions.add(il);
        if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
    }

    static void guardLambda(MethodNode mn) {
        AbstractInsnNode first = firstReal(mn.instructions);
        if (first == null) {
            throw new IllegalStateException("Empty lambda$getAlternators$0");
        }
        LabelNode lLoaded = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lLoaded));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lLoaded);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.insertBefore(first, guard);
    }

    static void verifyClassBytes(byte[] bytes) throws Exception {
        ClassNode chk = new ClassNode(Opcodes.ASM9);
        new ClassReader(bytes).accept(new CheckClassAdapter(chk, false), 0);
        if ((chk.version & 0xFFFF) > 69) {
            throw new IllegalStateException("Class major > 69: " + (chk.version & 0xFFFF));
        }
        Set<String> seenFields = new HashSet<>();
        for (FieldNode fn : chk.fields) {
            if (!seenFields.add(fn.name + ":" + fn.desc)) {
                throw new IllegalStateException("Duplicate field: " + fn.name + ":" + fn.desc);
            }
        }
        Set<String> seenMethods = new HashSet<>();
        for (MethodNode mn : chk.methods) {
            if (!seenMethods.add(mn.name + ":" + mn.desc)) {
                throw new IllegalStateException("Duplicate method: " + mn.name + ":" + mn.desc);
            }
        }
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : chk.methods) {
            if (mn.instructions != null && mn.instructions.size() > 0) {
                analyzer.analyze(chk.name, mn);
            }
        }
    }
}
"""


def resolve_jar(target: Path) -> Path:
    return target / TARGET_JAR_NAME if target.is_dir() else target


def rewrite_jar(jar_path: Path, new_cls_bytes: bytes) -> None:
    fd, tmp_name = tempfile.mkstemp(
        dir=str(jar_path.parent), prefix=jar_path.stem + ".", suffix=".oalgo_tmp"
    )
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                name = info.filename
                if is_signature_entry(name):
                    continue
                if name in seen:
                    raise ValueError(f"Duplicate entry in {jar_path.name}: {name}")
                seen.add(name)
                data = new_cls_bytes if name == TARGET_CLASS else zin.read(name)

                fn_low = name.lower()
                is_nested_jar = (
                    fn_low.startswith("meta-inf/jarjar/") or fn_low.startswith("meta-inf/jars/")
                ) and fn_low.endswith(".jar")
                compress = (
                    zipfile.ZIP_STORED
                    if (info.is_dir() or is_nested_jar or info.compress_type == zipfile.ZIP_STORED)
                    else zipfile.ZIP_DEFLATED
                )
                out_info = zipfile.ZipInfo(name, date_time=info.date_time)
                out_info.compress_type = compress
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = b"" if compress == zipfile.ZIP_STORED else info.extra
                if compress == zipfile.ZIP_STORED:
                    out_info.file_size = len(data)
                    out_info.compress_size = len(data)
                    out_info.CRC = zlib.crc32(data) & 0xFFFFFFFF
                zout.writestr(out_info, data, compress_type=compress)

        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def run_patch(jar_path: Path, apply: bool, asm_dir: str | None) -> int:
    if not jar_path.is_file():
        print(f"[ERR] JAR not found: {jar_path}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            print(f"[ERR] Missing {TARGET_CLASS} in {jar_path}", file=sys.stderr)
            return 2
        raw = zf.read(TARGET_CLASS)

    javac_exe, java_exe = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)

    with tempfile.TemporaryDirectory(prefix="oalgo_ae2_flux_") as td:
        wd = Path(td)
        in_cls = wd / "in.class"
        out_cls = wd / "out.class"
        in_cls.write_bytes(raw)

        src = wd / "PatchAe2FluxCrafterCache.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        subprocess.run([javac_exe, "--release", "25", "-cp", asm_cp, "-d", str(wd), str(src)], check=True)

        run_cp = f"{wd}{os.pathsep}{asm_cp}"
        mode = "apply" if apply else "check"
        proc = subprocess.run(
            [java_exe, "-cp", run_cp, "PatchAe2FluxCrafterCache", mode, str(in_cls), str(out_cls)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if proc.stdout.strip():
            print(proc.stdout.strip())
        if proc.stderr.strip():
            print(proc.stderr.strip(), file=sys.stderr)

        if not apply:
            return proc.returncode
        if proc.returncode != 0:
            return 2

        if not out_cls.is_file():
            print(f"[ALREADY_PATCHED] {jar_path} (sha256={sha256_file(jar_path)})")
            return 0

        rewrite_jar(jar_path, out_cls.read_bytes())

        # Post-apply check on written JAR
        with zipfile.ZipFile(jar_path, "r") as zf:
            in_cls.write_bytes(zf.read(TARGET_CLASS))
        chk = subprocess.run(
            [java_exe, "-cp", run_cp, "PatchAe2FluxCrafterCache", "check", str(in_cls), str(out_cls)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if chk.returncode != 0:
            print(f"[ERR] Post-apply check failed: {chk.stdout} {chk.stderr}", file=sys.stderr)
            return 2

        print(f"[PATCHED] {jar_path} (sha256={sha256_file(jar_path)})")
        return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Idempotent ASM patcher adding 20-tick cache & isLoaded guard to FluxCrafterPatternProviderBlockEntity."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", metavar="JAR_OR_DIR", help="Read-only check (0=patched, 1=unpatched, 2=error)")
    mode.add_argument("--apply", metavar="JAR_OR_DIR", help="Apply patch in place atomically (idempotent)")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9 JARs")
    args = parser.parse_args(argv)

    jar_path = resolve_jar(Path(args.check or args.apply))
    try:
        return run_patch(jar_path, apply=bool(args.apply), asm_dir=args.asm_dir)
    except Exception as exc:
        print(f"[ERR] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
