#!/usr/bin/env python3
"""Fix TileFusionCraftingCore.oalgo$collectInjectors ClassCastException on MC 26.4.

Root cause:
  `patch_swarm_v23_tech_audit_draconic_26_4.py` replaced the stream scan in
  `TileFusionCraftingCore.updateInjectors()` with a zero-alloc `MutableBlockPos`
  arm-scanning helper:
    `private static List oalgo$collectInjectors(Level, BlockPos, int)`
  In all three axial loops (X, Y, Z arms), the emitted bytecode checks
  `level.getBlockEntity(mpos) instanceof TileFusionCraftingInjector`, then
  mistakenly appends `mpos.immutable()` (`net.minecraft.core.BlockPos`) to the
  returned `List` instead of the `TileFusionCraftingInjector` `BlockEntity`.
  When `updateInjectors()` iterates that list and casts each element to
  `TileFusionCraftingInjector` (line 186), right-clicking a Fusion Crafting Core
  throws:
    `ClassCastException: class net.minecraft.core.BlockPos cannot be cast to`
    `class com.brandon3055.draconicevolution.blocks.tileentity.TileFusionCraftingInjector`
  and disconnects the player with "Network Protocol Error".

Fix (idempotent, deterministic, OW2 ASM 9.x):
  Rewrite each of the three matching axial-loop sites in
  `TileFusionCraftingCore.oalgo$collectInjectors`:
    - Store the result of `Level.getBlockEntity(BlockPos)` in unused local slot 11
      (`ASTORE 11`).
    - Test `ALOAD 11; INSTANCEOF TileFusionCraftingInjector; IFEQ <skip>`.
    - Append `ALOAD 11; CHECKCAST TileFusionCraftingInjector` to `out` (`ALOAD 3`)
      instead of `mpos.immutable()`.
  Uses `ClassReader.EXPAND_FRAMES` + `ClassWriter.COMPUTE_MAXS` (no `COMPUTE_FRAMES`),
  leaves all existing `FrameNode`s and `StackMapTable` targets untouched, and
  verifies every method with `CheckClassAdapter` + `BasicVerifier`.
  Preserves `ZIP_STORED` on nested `.jar` entries and strips signature entries.

Prerequisite:
  Requires `patch_swarm_v23_tech_audit_draconic_26_4.py` to have already added
  `TileFusionCraftingCore.oalgo$collectInjectors`.

Usage:
  python port/tools/patch_w2_de_fusion_injectors_26_4.py --check <jar_or_mods_dir>
  python port/tools/patch_w2_de_fusion_injectors_26_4.py --apply <jar_or_mods_dir>
  python port/tools/patch_w2_de_fusion_injectors_26_4.py --self-test <jar_or_mods_dir>
Exit code: 0 patched/up to date, 1 unpatched (--check), 2 error.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
)

TARGET_JAR_NAME = "Draconic-Suite-26.4.jar"
TARGET_CLASS = "com/brandon3055/draconicevolution/blocks/tileentity/TileFusionCraftingCore.class"
NEG_CLASS = "com/brandon3055/draconicevolution/DEConfig.class"
DEFLATE_LEVEL = 6

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchDeFusionInjectors {
    static final String CORE = "com/brandon3055/draconicevolution/blocks/tileentity/TileFusionCraftingCore";
    static final String INJ = "com/brandon3055/draconicevolution/blocks/tileentity/TileFusionCraftingInjector";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String BPOS = "net/minecraft/core/BlockPos";
    static final String MBPOS = "net/minecraft/core/BlockPos$MutableBlockPos";
    static final String BE = "net/minecraft/world/level/block/entity/BlockEntity";
    static final String METHOD = "oalgo$collectInjectors";
    static final String DESC = "(L" + LEVEL + ";L" + BPOS + ";I)Ljava/util/List;";
    static final int EXPECTED_SITES = 3;
    static final int BE_LOCAL = 11;

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        if ("check".equals(mode)) {
            byte[] data = Files.readAllBytes(Path.of(args[1]));
            ClassNode cn = readCn(data);
            int[] counts = inspect(cn);
            if (counts[0] == 0 && counts[1] == EXPECTED_SITES) {
                System.out.println("PATCHED sites=" + counts[1]);
                return;
            }
            if (counts[0] == EXPECTED_SITES && counts[1] == 0) {
                System.out.println("UNPATCHED sites=" + counts[0]);
                System.exit(1);
            }
            throw new IllegalStateException("UNEXPECTED_STATE buggy=" + counts[0] + " fixed=" + counts[1]);
        }
        if ("apply".equals(mode)) {
            Path inPath = Path.of(args[1]);
            Path outPath = Path.of(args[2]);
            byte[] data = Files.readAllBytes(inPath);
            ClassNode cn = readCn(data);
            int[] counts = inspect(cn);
            if (counts[0] == 0 && counts[1] == EXPECTED_SITES) {
                System.out.println("ALREADY_PATCHED sites=" + counts[1]);
                return;
            }
            if (counts[0] != EXPECTED_SITES || counts[1] != 0) {
                throw new IllegalStateException("PRECONDITION_FAIL buggy=" + counts[0] + " fixed=" + counts[1]);
            }
            patch(cn);
            byte[] out = writeAndVerify(cn);
            ClassNode recheck = readCn(out);
            int[] after = inspect(recheck);
            if (after[0] != 0 || after[1] != EXPECTED_SITES) {
                throw new IllegalStateException("POSTCONDITION_FAIL buggy=" + after[0] + " fixed=" + after[1]);
            }
            Files.write(outPath, out);
            System.out.println("PATCHED sites=" + after[1] + " methods=" + recheck.methods.size());
            return;
        }
        if ("negcheck".equals(mode)) {
            byte[] data = Files.readAllBytes(Path.of(args[1]));
            ClassNode cn = readCn(data);
            int[] counts = inspect(cn);
            if (counts[0] == EXPECTED_SITES && counts[1] == 0) {
                System.out.println("UNEXPECTED_MATCH");
                return;
            }
            throw new IllegalStateException("NEG_REJECTED");
        }
        if ("synth".equals(mode)) {
            Path outDir = Path.of(args[1]);
            Files.createDirectories(outDir);
            byte[] buggy = buildSyntheticCore(EXPECTED_SITES);
            byte[] partial = buildSyntheticCore(EXPECTED_SITES - 1);
            Files.write(outDir.resolve("synth_buggy.class"), buggy);
            Files.write(outDir.resolve("synth_partial.class"), partial);
            System.out.println("SYNTH_BUILT");
            return;
        }
        throw new IllegalArgumentException("Unknown mode: " + mode);
    }

    static ClassNode readCn(byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        if (cn.methods == null) return null;
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n != null && n.getOpcode() < 0) {
            n = n.getNext();
        }
        return n;
    }

    static boolean isAload(AbstractInsnNode n, int var) {
        return n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == var;
    }

    static boolean isAstore(AbstractInsnNode n, int var) {
        return n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == var;
    }

    static boolean isCall(AbstractInsnNode n, int opcode, String owner, String name, String desc, boolean itf) {
        return n instanceof MethodInsnNode mi
            && mi.getOpcode() == opcode
            && owner.equals(mi.owner)
            && name.equals(mi.name)
            && desc.equals(mi.desc)
            && mi.itf == itf;
    }

    static boolean isType(AbstractInsnNode n, int opcode, String desc) {
        return n instanceof TypeInsnNode ti && ti.getOpcode() == opcode && desc.equals(ti.desc);
    }

    static boolean isBuggySite(AbstractInsnNode[] seq) {
        for (AbstractInsnNode n : seq) {
            if (n == null) return false;
        }
        return isAload(seq[0], 0)
            && isAload(seq[1], 7)
            && isCall(seq[2], Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockEntity", "(L" + BPOS + ";)L" + BE + ";", false)
            && isType(seq[3], Opcodes.INSTANCEOF, INJ)
            && seq[4] instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFEQ
            && isAload(seq[5], 3)
            && isAload(seq[6], 7)
            && isCall(seq[7], Opcodes.INVOKEVIRTUAL, MBPOS, "immutable", "()L" + BPOS + ";", false)
            && isCall(seq[8], Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true)
            && seq[9].getOpcode() == Opcodes.POP;
    }

    static boolean isFixedSite(AbstractInsnNode[] seq) {
        for (AbstractInsnNode n : seq) {
            if (n == null) return false;
        }
        return isAload(seq[0], 0)
            && isAload(seq[1], 7)
            && isCall(seq[2], Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockEntity", "(L" + BPOS + ";)L" + BE + ";", false)
            && isAstore(seq[3], BE_LOCAL)
            && isAload(seq[4], BE_LOCAL)
            && isType(seq[5], Opcodes.INSTANCEOF, INJ)
            && seq[6] instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFEQ
            && isAload(seq[7], 3)
            && isAload(seq[8], BE_LOCAL)
            && isType(seq[9], Opcodes.CHECKCAST, INJ)
            && isCall(seq[10], Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true)
            && seq[11].getOpcode() == Opcodes.POP;
    }

    static AbstractInsnNode[] realWindow(AbstractInsnNode start, int count) {
        AbstractInsnNode[] seq = new AbstractInsnNode[count];
        AbstractInsnNode cur = start;
        for (int i = 0; i < count; i++) {
            if (cur == null) return seq;
            seq[i] = cur;
            cur = nextReal(cur);
        }
        return seq;
    }

    static int[] inspect(ClassNode cn) {
        if (!CORE.equals(cn.name)) {
            throw new IllegalStateException("WRONG_CLASS: " + cn.name);
        }
        MethodNode mn = findMethod(cn, METHOD, DESC);
        if (mn == null) {
            throw new IllegalStateException("MISSING_METHOD: " + METHOD + DESC);
        }
        int buggy = 0;
        int fixed = 0;
        int immutableCalls = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() < 0) continue;
            if (isCall(n, Opcodes.INVOKEVIRTUAL, MBPOS, "immutable", "()L" + BPOS + ";", false)) {
                immutableCalls++;
            }
            if (isBuggySite(realWindow(n, 10))) {
                buggy++;
            } else if (isFixedSite(realWindow(n, 12))) {
                fixed++;
            }
        }
        if (buggy != immutableCalls) {
            throw new IllegalStateException("UNMATCHED_IMMUTABLE_CALLS buggy=" + buggy + " immutable=" + immutableCalls);
        }
        MethodNode caller = findMethod(cn, "updateInjectors", "()Z");
        if (caller == null) {
            throw new IllegalStateException("MISSING_CALLER: updateInjectors()Z");
        }
        boolean callsHelper = false;
        for (AbstractInsnNode n = caller.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isCall(n, Opcodes.INVOKESTATIC, CORE, METHOD, DESC, false)) {
                callsHelper = true;
                break;
            }
        }
        if (!callsHelper) {
            throw new IllegalStateException("CALLER_DOES_NOT_INVOKE_HELPER");
        }
        return new int[]{buggy, fixed};
    }

    static void ensureLocalFree(MethodNode mn, int slot) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.var >= slot) {
                throw new IllegalStateException("LOCAL_SLOT_IN_USE: " + vi.var);
            }
            if (n instanceof IincInsnNode ii && ii.var >= slot) {
                throw new IllegalStateException("IINC_SLOT_IN_USE: " + ii.var);
            }
        }
    }

    static void patch(ClassNode cn) {
        MethodNode mn = findMethod(cn, METHOD, DESC);
        ensureLocalFree(mn, BE_LOCAL);
        List<AbstractInsnNode[]> matches = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() < 0) continue;
            AbstractInsnNode[] w = realWindow(n, 10);
            if (isBuggySite(w)) {
                matches.add(w);
            }
        }
        if (matches.size() != EXPECTED_SITES) {
            throw new IllegalStateException("EXPECTED_" + EXPECTED_SITES + "_SITES_GOT_" + matches.size());
        }
        for (AbstractInsnNode[] w : matches) {
            // w[2] = INVOKEVIRTUAL Level.getBlockEntity
            // w[3] = INSTANCEOF TileFusionCraftingInjector
            // w[6] = ALOAD 7 (mpos)
            // w[7] = INVOKEVIRTUAL MutableBlockPos.immutable
            InsnList storeAndReload = new InsnList();
            storeAndReload.add(new VarInsnNode(Opcodes.ASTORE, BE_LOCAL));
            storeAndReload.add(new VarInsnNode(Opcodes.ALOAD, BE_LOCAL));
            mn.instructions.insert(w[2], storeAndReload);

            InsnList pushInj = new InsnList();
            pushInj.add(new VarInsnNode(Opcodes.ALOAD, BE_LOCAL));
            pushInj.add(new TypeInsnNode(Opcodes.CHECKCAST, INJ));
            mn.instructions.insertBefore(w[6], pushInj);
            mn.instructions.remove(w[6]);
            mn.instructions.remove(w[7]);
        }
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        ClassNode chk = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(chk, false), ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : chk.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            try {
                analyzer.analyze(chk.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException("VERIFY_FAIL " + chk.name + "#" + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
        return bytes;
    }

    // Minimal synthetic class replicating the exact 3-arm buggy oalgo$collectInjectors bytecode.
    static byte[] buildSyntheticCore(int arms) throws Exception {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC;
        cn.name = CORE;
        cn.superName = "java/lang/Object";

        MethodNode init = new MethodNode(Opcodes.ACC_PUBLIC, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        MethodNode caller = new MethodNode(Opcodes.ACC_PUBLIC, "updateInjectors", "()Z", null, null);
        caller.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        caller.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        caller.instructions.add(new InsnNode(Opcodes.ICONST_1));
        caller.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CORE, METHOD, DESC, false));
        caller.instructions.add(new InsnNode(Opcodes.POP));
        caller.instructions.add(new InsnNode(Opcodes.ICONST_1));
        caller.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(caller);

        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, METHOD, DESC, null, null);
        InsnList il = m.instructions;
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getZ", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new TypeInsnNode(Opcodes.NEW, MBPOS));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MBPOS, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));

        Object[] fl = {
            LEVEL, BPOS, Opcodes.INTEGER, "java/util/List",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MBPOS,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
        };
        int[][] offsets = {{1, 0, 0}, {0, 1, 0}, {0, 0, 1}};
        for (int a = 0; a < arms; a++) {
            LabelNode next = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new InsnNode(Opcodes.ICONST_0 + offsets[a][0]));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new InsnNode(Opcodes.ICONST_0 + offsets[a][1]));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new InsnNode(Opcodes.ICONST_0 + offsets[a][2]));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MBPOS, "set", "(III)L" + MBPOS + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BPOS + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, next));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockEntity", "(L" + BPOS + ";)L" + BE + ";", false));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, INJ));
            il.add(new JumpInsnNode(Opcodes.IFEQ, next));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MBPOS, "immutable", "()L" + BPOS + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(next);
            il.add(new FrameNode(Opcodes.F_NEW, fl.length, fl, 0, new Object[]{}));
        }
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(m);
        return writeAndVerify(cn);
    }
}
"""

SYNTH_RUNTIME_HARNESS = {
    "net/minecraft/core/BlockPos.java": """
package net.minecraft.core;
import java.util.Objects;
public class BlockPos {
    public final int x, y, z;
    public BlockPos(int x, int y, int z) { this.x = x; this.y = y; this.z = z; }
    public int getX() { return x; }
    public int getY() { return y; }
    public int getZ() { return z; }
    public boolean equals(Object o) {
        return o instanceof BlockPos p && p.x == x && p.y == y && p.z == z;
    }
    public int hashCode() { return Objects.hash(x, y, z); }
    public static class MutableBlockPos extends BlockPos {
        public MutableBlockPos() { super(0, 0, 0); }
        private int mx, my, mz;
        public MutableBlockPos set(int x, int y, int z) { mx = x; my = y; mz = z; return this; }
        public int getX() { return mx; }
        public int getY() { return my; }
        public int getZ() { return mz; }
        public BlockPos immutable() { return new BlockPos(mx, my, mz); }
        public boolean equals(Object o) {
            return o instanceof BlockPos p && p.getX() == mx && p.getY() == my && p.getZ() == mz;
        }
        public int hashCode() { return Objects.hash(mx, my, mz); }
    }
}
""",
    "net/minecraft/world/level/block/entity/BlockEntity.java": """
package net.minecraft.world.level.block.entity;
public class BlockEntity {}
""",
    "com/brandon3055/draconicevolution/blocks/tileentity/TileFusionCraftingInjector.java": """
package com.brandon3055.draconicevolution.blocks.tileentity;
import net.minecraft.world.level.block.entity.BlockEntity;
public class TileFusionCraftingInjector extends BlockEntity {
    public final String tag;
    public TileFusionCraftingInjector(String tag) { this.tag = tag; }
}
""",
    "net/minecraft/world/level/Level.java": """
package net.minecraft.world.level;
import java.util.*;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.block.entity.BlockEntity;
public class Level {
    public final Map<BlockPos, BlockEntity> bes = new HashMap<>();
    public final Set<BlockPos> unloaded = new HashSet<>();
    public boolean isLoaded(BlockPos p) { return !unloaded.contains(new BlockPos(p.getX(), p.getY(), p.getZ())); }
    public BlockEntity getBlockEntity(BlockPos p) { return bes.get(new BlockPos(p.getX(), p.getY(), p.getZ())); }
}
""",
    "RunSynthTest.java": """
import java.util.List;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.entity.BlockEntity;
import com.brandon3055.draconicevolution.blocks.tileentity.TileFusionCraftingCore;
import com.brandon3055.draconicevolution.blocks.tileentity.TileFusionCraftingInjector;
public class RunSynthTest {
    public static void main(String[] args) {
        Level lvl = new Level();
        TileFusionCraftingInjector ix = new TileFusionCraftingInjector("X");
        TileFusionCraftingInjector iy = new TileFusionCraftingInjector("Y");
        TileFusionCraftingInjector iz = new TileFusionCraftingInjector("Z");
        lvl.bes.put(new BlockPos(1, 0, 0), ix);
        lvl.bes.put(new BlockPos(0, 1, 0), iy);
        lvl.bes.put(new BlockPos(0, 0, 1), iz);
        List<?> out = TileFusionCraftingCore.oalgo$collectInjectors(lvl, new BlockPos(0, 0, 0), 2);
        if (out.size() != 3) throw new AssertionError("expected 3, got " + out.size());
        String[] tags = {"X", "Y", "Z"};
        for (int i = 0; i < 3; i++) {
            TileFusionCraftingInjector t = (TileFusionCraftingInjector) out.get(i);
            if (!tags[i].equals(t.tag)) throw new AssertionError("arm " + i + " tag=" + t.tag);
        }
        // Non-injector and unloaded positions must be skipped cleanly.
        lvl.bes.put(new BlockPos(0, 1, 0), new BlockEntity());
        lvl.unloaded.add(new BlockPos(0, 0, 1));
        List<?> out2 = TileFusionCraftingCore.oalgo$collectInjectors(lvl, new BlockPos(0, 0, 0), 2);
        if (out2.size() != 1 || out2.get(0) != ix) throw new AssertionError("filter failed: " + out2);
        System.out.println("SYNTH_RUNTIME_OK");
    }
}
""",
}


def resolve_jar(target: Path) -> Path:
    if target.is_dir():
        return target / TARGET_JAR_NAME
    return target


def compile_helper(wd: Path, asm_cp: str) -> None:
    javac, _ = find_java_tools()
    src = wd / "PatchDeFusionInjectors.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    r = subprocess.run([javac, "-cp", asm_cp, str(src)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stderr}\n{r.stdout}")


def run_helper(wd: Path, asm_cp: str, *args: str) -> tuple[int, str]:
    _, java = find_java_tools()
    r = subprocess.run(
        [java, "-cp", f"{asm_cp}{os.pathsep}{wd}", "PatchDeFusionInjectors", *args],
        capture_output=True,
        text=True,
    )
    out = (r.stdout + "\n" + r.stderr).strip()
    return r.returncode, out


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL) as zout:
                for info in zin.infolist():
                    if info.filename in seen or is_signature_entry(info.filename):
                        continue
                    seen.add(info.filename)
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    zi.external_attr = info.external_attr
                    zi.internal_attr = info.internal_attr
                    zi.create_system = info.create_system
                    zi.comment = info.comment
                    zi.extra = b"" if info.compress_type == zipfile.ZIP_STORED else info.extra
                    store = info.is_dir() or info.filename.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED
                    if store:
                        zi.compress_type = zipfile.ZIP_STORED
                        zi.file_size = len(data)
                        zi.compress_size = len(data)
                        zi.CRC = zlib.crc32(data) & 0xFFFFFFFF
                        zout.writestr(zi, data, compress_type=zipfile.ZIP_STORED)
                    else:
                        zi.compress_type = zipfile.ZIP_DEFLATED
                        zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED)
        bad, bad_jij, dupes = verify_jar(tmp_path)
        if bad is not None or bad_jij or dupes:
            raise RuntimeError(f"OUTPUT_JAR_INVALID testzip={bad} bad_jij={bad_jij} dupes={dupes}")
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def verify_jar(jar_path: Path) -> tuple[str | None, list[str], int]:
    bad_jij: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = zf.namelist()
        dupes = len(names) - len(set(names))
        bad = zf.testzip()
        for info in zf.infolist():
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    bad_jij.append(info.filename)
    return bad, bad_jij, dupes


def run_javap_check(jar_path: Path) -> None:
    _, java = find_java_tools()
    javap = str(Path(java).with_name("javap.exe" if os.name == "nt" else "javap"))
    cls_name = TARGET_CLASS[:-6].replace("/", ".")
    r = subprocess.run(
        [javap, "-cp", str(jar_path), "-p", "-c", "-v", cls_name],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if r.returncode != 0 or "Error:" in r.stderr:
        raise RuntimeError(f"javap failed rc={r.returncode}:\n{r.stderr[:2000]}")
    marker = "private static java.util.List oalgo$collectInjectors("
    idx = r.stdout.find(marker)
    if idx < 0:
        raise RuntimeError("javap output missing oalgo$collectInjectors")
    body = r.stdout[idx:]
    end_idx = body.find("\n\n")
    if end_idx > 0:
        body = body[:end_idx]
    if "MutableBlockPos.immutable" in body:
        raise RuntimeError("javap still shows MutableBlockPos.immutable in oalgo$collectInjectors")
    cast_count = body.count("checkcast")
    if cast_count != 3:
        raise RuntimeError(f"expected 3 checkcast in oalgo$collectInjectors, got {cast_count}")


def check_jar(jar_path: Path, wd: Path, asm_cp: str) -> tuple[int, str]:
    cls_file = wd / "chk.class"
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            return 2, f"MISSING_CLASS {TARGET_CLASS}"
        cls_file.write_bytes(zf.read(TARGET_CLASS))
    return run_helper(wd, asm_cp, "check", str(cls_file))


def apply_jar(jar_path: Path, wd: Path, asm_cp: str) -> tuple[int, str]:
    in_cls = wd / "in.class"
    out_cls = wd / "out.class"
    if out_cls.exists():
        out_cls.unlink()
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            return 2, f"MISSING_CLASS {TARGET_CLASS}"
        in_cls.write_bytes(zf.read(TARGET_CLASS))
    rc, msg = run_helper(wd, asm_cp, "apply", str(in_cls), str(out_cls))
    if rc != 0:
        return 2, msg
    if not out_cls.exists():
        return 0, msg
    rewrite_jar(jar_path, {TARGET_CLASS: out_cls.read_bytes()})
    return 0, msg


def run_synthetic_tests(wd: Path, asm_cp: str) -> None:
    synth_dir = wd / "synth"
    rc, msg = run_helper(wd, asm_cp, "synth", str(synth_dir))
    if rc != 0:
        raise RuntimeError(f"synth build failed: {msg}")
    buggy = synth_dir / "synth_buggy.class"
    partial = synth_dir / "synth_partial.class"
    patched = synth_dir / "synth_patched.class"

    rc_pre, msg_pre = run_helper(wd, asm_cp, "check", str(buggy))
    if rc_pre != 1 or "UNPATCHED" not in msg_pre:
        raise RuntimeError(f"synth pre-check failed: rc={rc_pre} {msg_pre}")

    rc_part, _ = run_helper(wd, asm_cp, "apply", str(partial), str(synth_dir / "partial_out.class"))
    if rc_part == 0:
        raise RuntimeError("synth partial negative check unexpectedly succeeded")

    rc_app, msg_app = run_helper(wd, asm_cp, "apply", str(buggy), str(patched))
    if rc_app != 0 or not patched.exists():
        raise RuntimeError(f"synth apply failed: rc={rc_app} {msg_app}")

    rc_post, msg_post = run_helper(wd, asm_cp, "check", str(patched))
    if rc_post != 0 or "PATCHED" not in msg_post:
        raise RuntimeError(f"synth post-check failed: rc={rc_post} {msg_post}")

    rc_idem, msg_idem = run_helper(wd, asm_cp, "apply", str(patched), str(synth_dir / "idem_out.class"))
    if rc_idem != 0 or "ALREADY_PATCHED" not in msg_idem or (synth_dir / "idem_out.class").exists():
        raise RuntimeError(f"synth idempotency failed: rc={rc_idem} {msg_idem}")

    # Compile and execute patched synthetic class against stub MC types.
    rt_src = wd / "rt_src"
    rt_cls = wd / "rt_cls"
    rt_src.mkdir(parents=True, exist_ok=True)
    rt_cls.mkdir(parents=True, exist_ok=True)
    core_dst = rt_cls / TARGET_CLASS
    core_dst.parent.mkdir(parents=True, exist_ok=True)
    core_dst.write_bytes(patched.read_bytes())

    java_files: list[str] = []
    for rel, code in SYNTH_RUNTIME_HARNESS.items():
        p = rt_src / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(code.lstrip(), encoding="utf-8")
        java_files.append(str(p))

    javac, java = find_java_tools()
    comp = subprocess.run([javac, "-cp", str(rt_cls), "-d", str(rt_cls), *java_files], capture_output=True, text=True)
    if comp.returncode != 0:
        raise RuntimeError(f"synth runtime javac failed:\n{comp.stderr}\n{comp.stdout}")
    run = subprocess.run([java, "-cp", str(rt_cls), "RunSynthTest"], capture_output=True, text=True)
    if run.returncode != 0 or "SYNTH_RUNTIME_OK" not in run.stdout:
        raise RuntimeError(f"synth runtime execution failed:\n{run.stderr}\n{run.stdout}")


def self_test(jar_path: Path) -> int:
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="w2_de_fusion_st_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        run_synthetic_tests(wd, asm_cp)

        s1 = wd / "s1.jar"
        s2 = wd / "s2.jar"
        shutil.copy2(jar_path, s1)
        shutil.copy2(jar_path, s2)

        rc_pre, msg_pre = check_jar(s1, wd, asm_cp)
        if rc_pre != 1:
            raise RuntimeError(f"real jar expected UNPATCHED (rc=1), got rc={rc_pre} {msg_pre}")

        rc1, msg1 = apply_jar(s1, wd, asm_cp)
        if rc1 != 0:
            raise RuntimeError(f"real jar apply #1 failed: rc={rc1} {msg1}")
        h1 = sha256_file(s1)

        rc_post, msg_post = check_jar(s1, wd, asm_cp)
        if rc_post != 0:
            raise RuntimeError(f"real jar post-check failed: rc={rc_post} {msg_post}")

        rc_idem, msg_idem = apply_jar(s1, wd, asm_cp)
        h1b = sha256_file(s1)
        idem = rc_idem == 0 and "ALREADY_PATCHED" in msg_idem and h1 == h1b

        rc2, msg2 = apply_jar(s2, wd, asm_cp)
        if rc2 != 0:
            raise RuntimeError(f"real jar apply #2 failed: rc={rc2} {msg2}")
        det = h1 == sha256_file(s2)

        bad, bad_jij, dupes = verify_jar(s1)
        run_javap_check(s1)

        neg_cls = wd / "neg.class"
        with zipfile.ZipFile(jar_path, "r") as zf:
            neg_cls.write_bytes(zf.read(NEG_CLASS))
        neg_rc, _ = run_helper(wd, asm_cp, "negcheck", str(neg_cls))
        neg_ok = neg_rc != 0

        print(
            f"SELF_TEST SYNTH=OK r1={msg1} post={msg_post} IDEM={idem} DET={det} "
            f"NEG={neg_ok} testzip={bad} bad_jij={len(bad_jij)} dupes={dupes} sha256={h1}"
        )
        ok = idem and det and neg_ok and bad is None and not bad_jij and dupes == 0
        return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("target", type=Path, help=f"Path to {TARGET_JAR_NAME} or mods directory")
    args = ap.parse_args()

    jar_path = resolve_jar(args.target)
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    if args.self_test:
        return self_test(jar_path)

    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="w2_de_fusion_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        if args.check:
            rc, msg = check_jar(jar_path, wd, asm_cp)
            print(f"CHECK {jar_path.name}: {msg}")
            return rc
        rc, msg = apply_jar(jar_path, wd, asm_cp)
        if rc != 0:
            print(f"ERROR {jar_path.name}: {msg}", file=sys.stderr)
            return rc
        run_javap_check(jar_path)
        print(f"APPLY {jar_path.name}: {msg} sha256={sha256_file(jar_path)}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
