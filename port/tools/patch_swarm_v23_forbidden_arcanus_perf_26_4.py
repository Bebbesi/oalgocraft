#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for ForbiddenArcanus-Suite perf & bad-code rework (MC 26.4).

Target jar (canonical path from client-v4-modlist.txt):
  merged-suites-v5/ForbiddenArcanus-Suite-26.4.jar

Fixes (11 classes):
1. `BlackHoleBlockEntity.serverTick`:
   - Replaces `level.getEntities(...).stream().filter(...).filter(...).toList()` with a
     zero-stream, zero-lambda indexed loop over `level.getEntities(...)`, skipping
     `BLACK_HOLE_UNAFFECTED` and `!isAffectedItem(itemEntity)` inline.
   - Replaces `thrownOutItems.removeIf(lambda)` with a reverse indexed loop guarded by
     `!thrownOutItems.isEmpty()`.
2. `AlloySlot`:
   - Lazily caches the hover tooltip `List<Component>` in instance field `oalgo$tooltip`
     built with an indexed loop over `requiredMaterials()`, eliminating per-frame `ArrayList`,
     `Component.literal`, `Stream`, and 2-lambda allocations while hovering a Clibano slot.
3. `FlyingLabelOverlay`:
   - Implements `Consumer<Component>` and reuses two `ArrayList<Component>` scratch buffers
     (`oalgo$bufA`, `oalgo$bufB`) so active frames allocate 0 lists and 0 `Consumer` lambdas,
     and idle frames perform 0 allocations. Also removes the dead initial `new ArrayList<>()`.
4. `DemolishingModifierBlockBreaker`:
   - Replaces `positions.stream().collect(Collectors.toMap(...))` in `<init>` with a direct
     `HashMap` loop.
   - Guards `level.hasChunkAt(pos)` before `level.getBlockState(pos)` in `checkPositions()`.
   - Prunes stale entries (`player.isRemoved() || level != player.level()`) from the static
     `ACTIVE_BREAKERS`/`ACTIVE_CLIENT_BREAKERS` maps inside `getOrCreate` to stop retaining
     disconnected `Player`/`Level` instances.
5. `DemolishingModifierBlockBreaker$BlockScanner.getValidPositions`:
   - Replaces `BlockPos.betweenClosedStream(...).filter(...).filter(...).map(...).toList()`
     with a zero-stream `BlockPos.betweenClosed(...)` loop into `ArrayList`.
6. `RitualRequirements.checkRequirements`:
   - Replaces `this.enhancers.stream().allMatch(enhancers::contains)` with an indexed loop.
7. `EnhancerResourceHandler.updateEnhancers`:
   - Replaces `this.stacks.stream().map(...).flatMap(Optional::stream).toList()` with an
     indexed loop.
8. `DarkTraderAI`:
   - Caches `ImmutableList.of(Activity.EMERGE)` in `private static final ImmutableList OALGO$EMERGE`
     instead of allocating on every `updateActivity` call.
9. `PlayerEvents.onPlayerTickPost`:
   - Guards `!feet.isEmpty()` before `level.holderOrThrow(BuiltInItemModifiers.MAGNETIZED)` and
     `!head.isEmpty()` before `level.holderOrThrow(BuiltInItemModifiers.AQUATIC)` to avoid
     per-tick registry lookups on unequipped players.
10. `ResearchDeskBlockEntity.clientTick`:
    - Eliminates the per-tick `Vec3.atCenterOf(pos)` allocation by computing `pos.getX() + 0.5`
      and `pos.getZ() + 0.5` inline.
11. `CreativeTabFactoryImpl.create`:
    - Removes leftover debug `System.out.println("TEST")` and `System.out.println("TEST2")`.
12. `data/c/tags/{block,item}/ores_in_ground/stone.json`:
    - Removes `forbidden_arcanus:stella_arcanum` from stone tags (keeps it in `deepslate.json`),
      fixing the 4x `almostunified.log` ERROR where a single ore block/item was bound to both
      `c:ores_in_ground/stone` and `c:ores_in_ground/deepslate`.

Uses OW2 ASM 9.x (`EXPAND_FRAMES`, `COMPUTE_MAXS`, explicit `Opcodes.F_NEW` frames,
`CheckClassAdapter`, `BasicVerifier`) and verifies patched classes with `java -Xverify:all`.

Usage:
  python -B port/tools/patch_swarm_v23_forbidden_arcanus_perf_26_4.py --check <jar>
  python -B port/tools/patch_swarm_v23_forbidden_arcanus_perf_26_4.py --apply <jar>
  python -B port/tools/patch_swarm_v23_forbidden_arcanus_perf_26_4.py --self-test [jar]
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_paths,
    find_java_tool,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\ForbiddenArcanus-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 4, 1, 0, 0, 0)

STELLA_STONE_TAGS = (
    "data/c/tags/block/ores_in_ground/stone.json",
    "data/c/tags/item/ores_in_ground/stone.json",
)
STELLA_ID = "forbidden_arcanus:stella_arcanum"

TARGET_CLASSES = [
    "com/stal111/forbidden_arcanus/common/block/entity/BlackHoleBlockEntity.class",
    "com/stal111/forbidden_arcanus/client/gui/components/clibano/AlloySlot.class",
    "com/stal111/forbidden_arcanus/client/gui/overlay/FlyingLabelOverlay.class",
    "com/stal111/forbidden_arcanus/common/item/modifier/DemolishingModifierBlockBreaker.class",
    "com/stal111/forbidden_arcanus/common/item/modifier/DemolishingModifierBlockBreaker$BlockScanner.class",
    "com/stal111/forbidden_arcanus/common/block/entity/forge/ritual/RitualRequirements.class",
    "com/stal111/forbidden_arcanus/common/block/entity/transfer/EnhancerResourceHandler.class",
    "com/stal111/forbidden_arcanus/common/entity/darktrader/DarkTraderAI.class",
    "com/stal111/forbidden_arcanus/common/event/PlayerEvents.class",
    "com/stal111/forbidden_arcanus/common/block/entity/desk/ResearchDeskBlockEntity.class",
    "net/valhelsia/valhelsia_core/api/common/item/tab/neoforge/CreativeTabFactoryImpl.class",
]

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchForbiddenArcanusPerf {
    static final String BLACK_HOLE = "com/stal111/forbidden_arcanus/common/block/entity/BlackHoleBlockEntity";
    static final String ALLOY_SLOT = "com/stal111/forbidden_arcanus/client/gui/components/clibano/AlloySlot";
    static final String FLYING_LABEL = "com/stal111/forbidden_arcanus/client/gui/overlay/FlyingLabelOverlay";
    static final String BREAKER = "com/stal111/forbidden_arcanus/common/item/modifier/DemolishingModifierBlockBreaker";
    static final String SCANNER = "com/stal111/forbidden_arcanus/common/item/modifier/DemolishingModifierBlockBreaker$BlockScanner";
    static final String RITUAL_REQ = "com/stal111/forbidden_arcanus/common/block/entity/forge/ritual/RitualRequirements";
    static final String ENHANCER_HANDLER = "com/stal111/forbidden_arcanus/common/block/entity/transfer/EnhancerResourceHandler";
    static final String DARK_TRADER_AI = "com/stal111/forbidden_arcanus/common/entity/darktrader/DarkTraderAI";
    static final String PLAYER_EVENTS = "com/stal111/forbidden_arcanus/common/event/PlayerEvents";
    static final String RESEARCH_DESK = "com/stal111/forbidden_arcanus/common/block/entity/desk/ResearchDeskBlockEntity";
    static final String CREATIVE_TAB = "net/valhelsia/valhelsia_core/api/common/item/tab/neoforge/CreativeTabFactoryImpl";

    static void require(boolean cond, String msg) {
        if (!cond) {
            System.err.println("PRECONDITION_FAIL: " + msg);
            System.exit(2);
        }
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        return findMethod(cn, name, desc) != null;
    }

    static boolean hasCall(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.owner.equals(owner) && m.name.equals(name)) return true;
        }
        return false;
    }

    static boolean hasLdc(MethodNode mn, Object cst) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode l && cst.equals(l.cst)) return true;
        }
        return false;
    }

    static void verifyClass(byte[] bytes, String name) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(cn, true), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + name + "#" + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static byte[] writeClass(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out, cn.name);
        return out;
    }

    static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static void stripDebug(InsnList il) {
        for (AbstractInsnNode n = il.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof LineNumberNode) il.remove(n);
            n = next;
        }
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode p = n.getPrevious();
        while (p != null && (p instanceof LabelNode || p instanceof LineNumberNode || p instanceof FrameNode)) {
            p = p.getPrevious();
        }
        return p;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode x = n.getNext();
        while (x != null && (x instanceof LabelNode || x instanceof LineNumberNode || x instanceof FrameNode)) {
            x = x.getNext();
        }
        return x;
    }

    static MethodNode ensureClinit(ClassNode cn) {
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        if (cl == null) {
            cl = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            cl.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(cl);
        }
        return cl;
    }

    static int patchCreativeTab(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "create", "(Ljava/util/function/Consumer;)Ljava/util/function/Supplier;");
        require(m != null, "CreativeTabFactoryImpl.create missing");
        boolean hasTest = hasLdc(m, "TEST") && hasLdc(m, "TEST2");
        if (!hasTest) {
            return hasCall(m, "java/io/PrintStream", "println") ? 2 : 0;
        }
        if (checkOnly) return 1;
        int removed = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof FieldInsnNode f && f.getOpcode() == Opcodes.GETSTATIC
                    && f.owner.equals("java/lang/System") && f.name.equals("out")) {
                AbstractInsnNode ldc = nextReal(n);
                AbstractInsnNode pr = ldc != null ? nextReal(ldc) : null;
                if (ldc instanceof LdcInsnNode l && ("TEST".equals(l.cst) || "TEST2".equals(l.cst))
                        && pr instanceof MethodInsnNode pm && pm.owner.equals("java/io/PrintStream") && pm.name.equals("println")) {
                    next = pr.getNext();
                    m.instructions.remove(n);
                    m.instructions.remove(ldc);
                    m.instructions.remove(pr);
                    removed++;
                }
            }
            n = next;
        }
        require(removed == 2, "CreativeTabFactoryImpl expected 2 System.out calls, removed " + removed);
        return 1;
    }

    static int patchDarkTraderAI(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "updateActivity", "(Lcom/stal111/forbidden_arcanus/common/entity/darktrader/DarkTrader;)V");
        require(m != null, "DarkTraderAI.updateActivity missing");
        boolean patched = hasField(cn, "OALGO$EMERGE");
        if (patched) return 0;
        require(hasCall(m, "com/google/common/collect/ImmutableList", "of"), "DarkTraderAI.updateActivity missing ImmutableList.of");
        if (checkOnly) return 1;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                "OALGO$EMERGE", "Lcom/google/common/collect/ImmutableList;", null, null));
        MethodNode cl = ensureClinit(cn);
        InsnList init = new InsnList();
        init.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/entity/schedule/Activity", "EMERGE",
                "Lnet/minecraft/world/entity/schedule/Activity;"));
        init.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/google/common/collect/ImmutableList", "of",
                "(Ljava/lang/Object;)Lcom/google/common/collect/ImmutableList;", false));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, DARK_TRADER_AI, "OALGO$EMERGE",
                "Lcom/google/common/collect/ImmutableList;"));
        cl.instructions.insert(init);

        InsnList body = new InsnList();
        body.add(new VarInsnNode(Opcodes.ALOAD, 0));
        body.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/stal111/forbidden_arcanus/common/entity/darktrader/DarkTrader",
                "getBrain", "()Lnet/minecraft/world/entity/ai/Brain;", false));
        body.add(new FieldInsnNode(Opcodes.GETSTATIC, DARK_TRADER_AI, "OALGO$EMERGE",
                "Lcom/google/common/collect/ImmutableList;"));
        body.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/ai/Brain",
                "setActiveActivityToFirstValid", "(Ljava/util/List;)V", false));
        body.add(new InsnNode(Opcodes.RETURN));
        m.instructions.clear();
        m.instructions.add(body);
        m.localVariables = null;
        return 1;
    }

    static int patchRitualReq(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "checkRequirements",
                "(Lcom/stal111/forbidden_arcanus/common/block/entity/forge/HephaestusForgeTier;Lnet/minecraft/core/HolderSet;Lcom/stal111/forbidden_arcanus/common/essence/EssenceSet;)Z");
        require(m != null, "RitualRequirements.checkRequirements missing");
        boolean hasStream = hasCall(m, "net/minecraft/core/HolderSet", "stream");
        if (!hasStream) return 0;
        if (checkOnly) return 1;
        InsnList il = new InsnList();
        LabelNode lFalse = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lOk = new LabelNode();
        Object[] topLocals = new Object[]{
                RITUAL_REQ,
                "com/stal111/forbidden_arcanus/common/block/entity/forge/HephaestusForgeTier",
                "net/minecraft/core/HolderSet",
                "com/stal111/forbidden_arcanus/common/essence/EssenceSet"
        };
        Object[] loopLocals = new Object[]{
                RITUAL_REQ,
                "com/stal111/forbidden_arcanus/common/block/entity/forge/HephaestusForgeTier",
                "net/minecraft/core/HolderSet",
                "com/stal111/forbidden_arcanus/common/essence/EssenceSet",
                "net/minecraft/core/HolderSet",
                Opcodes.INTEGER,
                Opcodes.INTEGER
        };
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RITUAL_REQ, "tier",
                "Lcom/stal111/forbidden_arcanus/common/block/entity/forge/TierPredicate;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/stal111/forbidden_arcanus/common/block/entity/forge/TierPredicate",
                "test", "(Lcom/stal111/forbidden_arcanus/common/block/entity/forge/HephaestusForgeTier;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RITUAL_REQ, "enhancers", "Lnet/minecraft/core/HolderSet;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/HolderSet", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(lLoop);
        il.add(fNew(loopLocals, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lOk));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/HolderSet", "get", "(I)Lnet/minecraft/core/Holder;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/HolderSet", "contains", "(Lnet/minecraft/core/Holder;)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        il.add(new IincInsnNode(5, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lFalse);
        il.add(fNew(topLocals, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lOk);
        il.add(fNew(loopLocals, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RITUAL_REQ, "getEffectiveEssences",
                "(Lnet/minecraft/core/HolderSet;)Lcom/stal111/forbidden_arcanus/common/essence/EssenceSet;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/stal111/forbidden_arcanus/common/essence/EssenceSet",
                "hasMoreThan", "(Lcom/stal111/forbidden_arcanus/common/essence/EssenceSet;)Z", false));
        il.add(new InsnNode(Opcodes.IRETURN));
        m.instructions.clear();
        m.instructions.add(il);
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        return 1;
    }

    static int patchEnhancerHandler(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "updateEnhancers", "()V");
        require(m != null, "EnhancerResourceHandler.updateEnhancers missing");
        if (!hasCall(m, "net/minecraft/core/NonNullList", "stream")) return 0;
        if (checkOnly) return 1;
        InsnList il = new InsnList();
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lDone = new LabelNode();
        Object[] locals = new Object[]{
                ENHANCER_HANDLER, "java/util/ArrayList", "net/minecraft/core/NonNullList", Opcodes.INTEGER, Opcodes.INTEGER
        };
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, ENHANCER_HANDLER, "stacks", "Lnet/minecraft/core/NonNullList;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "size", "()I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, ENHANCER_HANDLER, "stacks", "Lnet/minecraft/core/NonNullList;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "size", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(lLoop);
        il.add(fNew(locals, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "get", "(I)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/stal111/forbidden_arcanus/common/item/enhancer/EnhancerHelper",
                "getEnhancerHolder", "(Lnet/minecraft/world/item/ItemStack;)Ljava/util/Optional;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lNext);
        il.add(fNew(locals, new Object[0]));
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lDone);
        il.add(fNew(locals, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/HolderSet", "direct",
                "(Ljava/util/List;)Lnet/minecraft/core/HolderSet$Direct;", true));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, ENHANCER_HANDLER, "enhancers", "Lnet/minecraft/core/HolderSet;"));
        il.add(new InsnNode(Opcodes.RETURN));
        m.instructions.clear();
        m.instructions.add(il);
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        return 1;
    }

    static int patchAlloySlot(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "extractContents", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V");
        require(m != null, "AlloySlot.extractContents missing");
        if (hasField(cn, "oalgo$tooltip")) return 0;
        require(hasCall(m, "java/util/List", "stream"), "AlloySlot.extractContents missing List.stream");
        if (checkOnly) return 1;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$tooltip", "Ljava/util/List;", null, null));

        // Add helper method oalgo$getTooltip()Ljava/util/List;
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$getTooltip", "()Ljava/util/List;", null, null);
        InsnList hl = new InsnList();
        LabelNode lBuild = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new FieldInsnNode(Opcodes.GETFIELD, ALLOY_SLOT, "oalgo$tooltip", "Ljava/util/List;"));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 1));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new JumpInsnNode(Opcodes.IFNULL, lBuild));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new InsnNode(Opcodes.ARETURN));
        hl.add(lBuild);
        hl.add(fNew(new Object[]{ALLOY_SLOT, "java/util/List"}, new Object[0]));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new FieldInsnNode(Opcodes.GETFIELD, ALLOY_SLOT, "recipeHolder", "Lnet/minecraft/world/item/crafting/RecipeHolder;"));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeHolder", "value",
                "()Lnet/minecraft/world/item/crafting/Recipe;", false));
        hl.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/stal111/forbidden_arcanus/common/item/crafting/ClibanoAlloyingRecipe"));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/stal111/forbidden_arcanus/common/item/crafting/ClibanoAlloyingRecipe",
                "requiredMaterials", "()Ljava/util/List;", false));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 2));
        hl.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        hl.add(new InsnNode(Opcodes.DUP));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        hl.add(new InsnNode(Opcodes.ICONST_2));
        hl.add(new InsnNode(Opcodes.IADD));
        hl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 1));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new FieldInsnNode(Opcodes.GETFIELD, ALLOY_SLOT, "result", "Lnet/minecraft/world/item/ItemStack;"));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getItemName",
                "()Lnet/minecraft/network/chat/Component;", false));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        hl.add(new InsnNode(Opcodes.POP));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new LdcInsnNode("Requires:"));
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/network/chat/Component", "literal",
                "(Ljava/lang/String;)Lnet/minecraft/network/chat/MutableComponent;", true));
        hl.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/ChatFormatting", "GRAY", "Lnet/minecraft/ChatFormatting;"));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/chat/MutableComponent", "withStyle",
                "(Lnet/minecraft/ChatFormatting;)Lnet/minecraft/network/chat/MutableComponent;", false));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        hl.add(new InsnNode(Opcodes.POP));
        hl.add(new InsnNode(Opcodes.ICONST_0));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 3));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 4));
        Object[] loopLocals = new Object[]{ALLOY_SLOT, "java/util/List", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER};
        hl.add(lLoop);
        hl.add(fNew(loopLocals, new Object[0]));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 4));
        hl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/network/chat/CommonComponents", "space",
                "()Lnet/minecraft/network/chat/MutableComponent;", false));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        hl.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/stal111/forbidden_arcanus/common/block/entity/clibano/material/MoltenMaterial"));
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/stal111/forbidden_arcanus/client/gui/components/clibano/MaterialSlot",
                "getAmountComponent", "(Lcom/stal111/forbidden_arcanus/common/block/entity/clibano/material/MoltenMaterial;)Lnet/minecraft/network/chat/Component;", false));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/network/chat/Component", "copy",
                "()Lnet/minecraft/network/chat/MutableComponent;", true));
        hl.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/ChatFormatting", "GRAY", "Lnet/minecraft/ChatFormatting;"));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/chat/MutableComponent", "withStyle",
                "(Lnet/minecraft/ChatFormatting;)Lnet/minecraft/network/chat/MutableComponent;", false));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/chat/MutableComponent", "append",
                "(Lnet/minecraft/network/chat/Component;)Lnet/minecraft/network/chat/MutableComponent;", false));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        hl.add(new InsnNode(Opcodes.POP));
        hl.add(new IincInsnNode(3, 1));
        hl.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        hl.add(lDone);
        hl.add(fNew(loopLocals, new Object[0]));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new FieldInsnNode(Opcodes.PUTFIELD, ALLOY_SLOT, "oalgo$tooltip", "Ljava/util/List;"));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new InsnNode(Opcodes.ARETURN));
        helper.instructions.add(hl);
        cn.methods.add(helper);

        // Replace extractContents cleanly
        InsnList el = new InsnList();
        LabelNode lRet = new LabelNode();
        el.add(new VarInsnNode(Opcodes.ALOAD, 1));
        el.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/client/gui/GuiPipeline", "TEXTURED", "Lnet/minecraft/client/gui/GuiPipeline;"));
        el.add(new VarInsnNode(Opcodes.ALOAD, 0));
        el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALLOY_SLOT, "getSprite", "()Lnet/minecraft/resources/Identifier;", false));
        el.add(new VarInsnNode(Opcodes.ALOAD, 0));
        el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALLOY_SLOT, "getX", "()I", false));
        el.add(new VarInsnNode(Opcodes.ALOAD, 0));
        el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALLOY_SLOT, "getY", "()I", false));
        el.add(new VarInsnNode(Opcodes.ALOAD, 0));
        el.add(new FieldInsnNode(Opcodes.GETFIELD, ALLOY_SLOT, "width", "I"));
        el.add(new VarInsnNode(Opcodes.ALOAD, 0));
        el.add(new FieldInsnNode(Opcodes.GETFIELD, ALLOY_SLOT, "height", "I"));
        el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/GuiGraphicsExtractor", "blitSprite",
                "(Lnet/minecraft/client/gui/GuiPipeline;Lnet/minecraft/resources/Identifier;IIII)V", false));
        el.add(new VarInsnNode(Opcodes.ALOAD, 1));
        el.add(new VarInsnNode(Opcodes.ALOAD, 0));
        el.add(new FieldInsnNode(Opcodes.GETFIELD, ALLOY_SLOT, "result", "Lnet/minecraft/world/item/ItemStack;"));
        el.add(new VarInsnNode(Opcodes.ALOAD, 0));
        el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALLOY_SLOT, "getX", "()I", false));
        el.add(new InsnNode(Opcodes.ICONST_4));
        el.add(new InsnNode(Opcodes.IADD));
        el.add(new VarInsnNode(Opcodes.ALOAD, 0));
        el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALLOY_SLOT, "getY", "()I", false));
        el.add(new InsnNode(Opcodes.ICONST_4));
        el.add(new InsnNode(Opcodes.IADD));
        el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/GuiGraphicsExtractor", "fakeItem",
                "(Lnet/minecraft/world/item/ItemStack;II)V", false));
        el.add(new VarInsnNode(Opcodes.ALOAD, 0));
        el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALLOY_SLOT, "isHovered", "()Z", false));
        el.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        el.add(new VarInsnNode(Opcodes.ALOAD, 1));
        el.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
        el.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "font", "Lnet/minecraft/client/gui/Font;"));
        el.add(new VarInsnNode(Opcodes.ALOAD, 0));
        el.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALLOY_SLOT, "oalgo$getTooltip", "()Ljava/util/List;", false));
        el.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
        el.add(new VarInsnNode(Opcodes.ALOAD, 1));
        el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/GuiGraphicsExtractor", "mouseX", "()I", false));
        el.add(new VarInsnNode(Opcodes.ALOAD, 1));
        el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/GuiGraphicsExtractor", "mouseY", "()I", false));
        el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/GuiGraphicsExtractor", "setTooltipForNextFrame",
                "(Lnet/minecraft/client/gui/Font;Ljava/util/List;Ljava/util/Optional;II)V", false));
        el.add(lRet);
        el.add(fNew(new Object[]{ALLOY_SLOT, "net/minecraft/client/gui/GuiGraphicsExtractor"}, new Object[0]));
        el.add(new InsnNode(Opcodes.RETURN));
        m.instructions.clear();
        m.instructions.add(el);
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        return 1;
    }

    static int patchFlyingLabelOverlay(ClassNode cn, boolean checkOnly) {
        MethodNode ctor = findMethod(cn, "<init>", "()V");
        MethodNode render = findMethod(cn, "render", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V");
        MethodNode collect = findMethod(cn, "collectComponents", "(Ljava/util/List;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/phys/HitResult;)Ljava/util/List;");
        require(ctor != null && render != null && collect != null, "FlyingLabelOverlay methods missing");
        if (hasField(cn, "oalgo$bufA")) return 0;
        if (checkOnly) return 1;

        if (!cn.interfaces.contains("java/util/function/Consumer")) {
            cn.interfaces.add("java/util/function/Consumer");
        }
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, "oalgo$bufA", "Ljava/util/ArrayList;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, "oalgo$bufB", "Ljava/util/ArrayList;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$target", "Ljava/util/ArrayList;", null, null));

        // Init bufA and bufB in <init>
        for (AbstractInsnNode n = ctor.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                InsnList initBufs = new InsnList();
                initBufs.add(new VarInsnNode(Opcodes.ALOAD, 0));
                initBufs.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
                initBufs.add(new InsnNode(Opcodes.DUP));
                initBufs.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
                initBufs.add(new FieldInsnNode(Opcodes.PUTFIELD, FLYING_LABEL, "oalgo$bufA", "Ljava/util/ArrayList;"));
                initBufs.add(new VarInsnNode(Opcodes.ALOAD, 0));
                initBufs.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
                initBufs.add(new InsnNode(Opcodes.DUP));
                initBufs.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
                initBufs.add(new FieldInsnNode(Opcodes.PUTFIELD, FLYING_LABEL, "oalgo$bufB", "Ljava/util/ArrayList;"));
                ctor.instructions.insertBefore(n, initBufs);
                break;
            }
        }

        // Consumer.accept(Object)
        MethodNode accept = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_SYNTHETIC, "accept", "(Ljava/lang/Object;)V", null, null);
        accept.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        accept.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, FLYING_LABEL, "oalgo$target", "Ljava/util/ArrayList;"));
        accept.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        accept.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        accept.instructions.add(new InsnNode(Opcodes.POP));
        accept.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(accept);

        // Replace dead `new ArrayList<>()` at top of render() with `List.of()` (never allocates on idle frames!)
        int deadReplaced = 0;
        for (AbstractInsnNode n = render.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof TypeInsnNode t && t.getOpcode() == Opcodes.NEW && t.desc.equals("java/util/ArrayList")) {
                AbstractInsnNode d = nextReal(n);
                AbstractInsnNode inv = d != null ? nextReal(d) : null;
                if (d != null && d.getOpcode() == Opcodes.DUP && inv instanceof MethodInsnNode mi
                        && mi.owner.equals("java/util/ArrayList") && mi.name.equals("<init>") && mi.desc.equals("()V")) {
                    next = inv.getNext();
                    render.instructions.insertBefore(n, new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
                    render.instructions.remove(n);
                    render.instructions.remove(d);
                    render.instructions.remove(inv);
                    deadReplaced++;
                    break;
                }
            }
            n = next;
        }
        require(deadReplaced == 1, "FlyingLabelOverlay.render dead ArrayList not found");

        // Replace collectComponents to swap between bufA/bufB and pass `this` as Consumer (zero alloc!)
        InsnList cl = new InsnList();
        LabelNode lUseA = new LabelNode();
        LabelNode lPicked = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        Object[] locals5 = new Object[]{
                FLYING_LABEL, "java/util/List", "net/minecraft/world/item/ItemStack", "net/minecraft/world/phys/HitResult",
                "net/minecraft/client/Minecraft", "java/util/ArrayList"
        };
        Object[] loopLocals = new Object[]{
                FLYING_LABEL, "java/util/List", "net/minecraft/world/item/ItemStack", "net/minecraft/world/phys/HitResult",
                "net/minecraft/client/Minecraft", "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER
        };
        cl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
        cl.add(new VarInsnNode(Opcodes.ASTORE, 4));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cl.add(new FieldInsnNode(Opcodes.GETFIELD, FLYING_LABEL, "lastComponents", "Ljava/util/List;"));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cl.add(new FieldInsnNode(Opcodes.GETFIELD, FLYING_LABEL, "oalgo$bufA", "Ljava/util/ArrayList;"));
        cl.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lUseA));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cl.add(new FieldInsnNode(Opcodes.GETFIELD, FLYING_LABEL, "oalgo$bufB", "Ljava/util/ArrayList;"));
        cl.add(new JumpInsnNode(Opcodes.GOTO, lPicked));
        cl.add(lUseA);
        cl.add(fNew(new Object[]{FLYING_LABEL, "java/util/List", "net/minecraft/world/item/ItemStack", "net/minecraft/world/phys/HitResult", "net/minecraft/client/Minecraft"}, new Object[0]));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cl.add(new FieldInsnNode(Opcodes.GETFIELD, FLYING_LABEL, "oalgo$bufA", "Ljava/util/ArrayList;"));
        cl.add(lPicked);
        cl.add(fNew(new Object[]{FLYING_LABEL, "java/util/List", "net/minecraft/world/item/ItemStack", "net/minecraft/world/phys/HitResult", "net/minecraft/client/Minecraft"}, new Object[]{"java/util/ArrayList"}));
        cl.add(new VarInsnNode(Opcodes.ASTORE, 5));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        cl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "clear", "()V", false));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        cl.add(new FieldInsnNode(Opcodes.PUTFIELD, FLYING_LABEL, "oalgo$target", "Ljava/util/ArrayList;"));
        cl.add(new InsnNode(Opcodes.ICONST_0));
        cl.add(new VarInsnNode(Opcodes.ISTORE, 6));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        cl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        cl.add(new VarInsnNode(Opcodes.ISTORE, 7));
        cl.add(lLoop);
        cl.add(fNew(loopLocals, new Object[0]));
        cl.add(new VarInsnNode(Opcodes.ILOAD, 6));
        cl.add(new VarInsnNode(Opcodes.ILOAD, 7));
        cl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        cl.add(new VarInsnNode(Opcodes.ILOAD, 6));
        cl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        cl.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/stal111/forbidden_arcanus/client/gui/label/FlyingLabel"));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        cl.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        cl.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "player", "Lnet/minecraft/client/player/LocalPlayer;"));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/stal111/forbidden_arcanus/client/gui/label/FlyingLabel", "getComponents",
                "(Lnet/minecraft/client/multiplayer/ClientLevel;Lnet/minecraft/client/player/LocalPlayer;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/phys/HitResult;Ljava/util/function/Consumer;)V", true));
        cl.add(new IincInsnNode(6, 1));
        cl.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        cl.add(lDone);
        cl.add(fNew(loopLocals, new Object[0]));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cl.add(new InsnNode(Opcodes.ACONST_NULL));
        cl.add(new FieldInsnNode(Opcodes.PUTFIELD, FLYING_LABEL, "oalgo$target", "Ljava/util/ArrayList;"));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        cl.add(new InsnNode(Opcodes.ARETURN));
        collect.instructions.clear();
        collect.instructions.add(cl);
        collect.tryCatchBlocks.clear();
        collect.localVariables = null;
        return 1;
    }

    static int patchBlackHole(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "serverTick",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lcom/stal111/forbidden_arcanus/common/block/entity/BlackHoleBlockEntity;)V");
        require(m != null, "BlackHoleBlockEntity.serverTick missing");
        boolean hasStream = hasCall(m, "java/util/List", "stream");
        boolean hasRemoveIf = hasCall(m, "java/util/List", "removeIf");
        if (!hasStream && !hasRemoveIf) return 0;
        if (checkOnly) return 1;

        InsnList helper1 = new InsnList();
        MethodNode filter = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$filterEntities",
                "(Ljava/util/List;Lcom/stal111/forbidden_arcanus/common/block/entity/BlackHoleBlockEntity;)Ljava/util/List;", null, null);
        // Zero-stream filter into ArrayList only when non-empty (or return Collections.emptyList() if empty!)
        LabelNode lEmpty = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lSkip = new LabelNode();
        LabelNode lAdd = new LabelNode();
        LabelNode lDone = new LabelNode();
        helper1.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper1.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        helper1.add(new VarInsnNode(Opcodes.ISTORE, 2));
        helper1.add(new VarInsnNode(Opcodes.ILOAD, 2));
        helper1.add(new JumpInsnNode(Opcodes.IFNE, lEmpty));
        helper1.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
        helper1.add(new InsnNode(Opcodes.ARETURN));
        helper1.add(lEmpty);
        helper1.add(fNew(new Object[]{"java/util/List", BLACK_HOLE, Opcodes.INTEGER}, new Object[0]));
        helper1.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        helper1.add(new InsnNode(Opcodes.DUP));
        helper1.add(new VarInsnNode(Opcodes.ILOAD, 2));
        helper1.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        helper1.add(new VarInsnNode(Opcodes.ASTORE, 3));
        helper1.add(new InsnNode(Opcodes.ICONST_0));
        helper1.add(new VarInsnNode(Opcodes.ISTORE, 4));
        Object[] loopL = new Object[]{"java/util/List", BLACK_HOLE, Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER};
        Object[] loopL6 = new Object[]{"java/util/List", BLACK_HOLE, Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER, "net/minecraft/world/entity/Entity"};
        helper1.add(lLoop);
        helper1.add(fNew(loopL, new Object[0]));
        helper1.add(new VarInsnNode(Opcodes.ILOAD, 4));
        helper1.add(new VarInsnNode(Opcodes.ILOAD, 2));
        helper1.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        helper1.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper1.add(new VarInsnNode(Opcodes.ILOAD, 4));
        helper1.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        helper1.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/Entity"));
        helper1.add(new VarInsnNode(Opcodes.ASTORE, 5));
        helper1.add(new VarInsnNode(Opcodes.ALOAD, 5));
        helper1.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/stal111/forbidden_arcanus/util/ModTags$EntityTypes",
                "BLACK_HOLE_UNAFFECTED", "Lnet/minecraft/tags/TagKey;"));
        helper1.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "is", "(Lnet/minecraft/tags/TagKey;)Z", false));
        helper1.add(new JumpInsnNode(Opcodes.IFNE, lSkip));
        helper1.add(new VarInsnNode(Opcodes.ALOAD, 5));
        helper1.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/item/ItemEntity"));
        helper1.add(new JumpInsnNode(Opcodes.IFEQ, lAdd));
        helper1.add(new VarInsnNode(Opcodes.ALOAD, 1));
        helper1.add(new VarInsnNode(Opcodes.ALOAD, 5));
        helper1.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/item/ItemEntity"));
        helper1.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLACK_HOLE, "isAffectedItem", "(Lnet/minecraft/world/entity/item/ItemEntity;)Z", false));
        helper1.add(new JumpInsnNode(Opcodes.IFEQ, lSkip));
        helper1.add(lAdd);
        helper1.add(fNew(loopL6, new Object[0]));
        helper1.add(new VarInsnNode(Opcodes.ALOAD, 3));
        helper1.add(new VarInsnNode(Opcodes.ALOAD, 5));
        helper1.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        helper1.add(new InsnNode(Opcodes.POP));
        helper1.add(lSkip);
        helper1.add(fNew(loopL, new Object[0]));
        helper1.add(new IincInsnNode(4, 1));
        helper1.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        helper1.add(lDone);
        helper1.add(fNew(loopL, new Object[0]));
        helper1.add(new VarInsnNode(Opcodes.ALOAD, 3));
        helper1.add(new InsnNode(Opcodes.ARETURN));
        filter.instructions.add(helper1);
        cn.methods.add(filter);

        MethodNode prune = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$pruneDead", "(Ljava/util/List;)V", null, null);
        InsnList pl = new InsnList();
        LabelNode pLoop = new LabelNode();
        LabelNode pNext = new LabelNode();
        LabelNode pDone = new LabelNode();
        Object[] pLoc = new Object[]{"java/util/List", Opcodes.INTEGER};
        pl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        pl.add(new InsnNode(Opcodes.ICONST_1));
        pl.add(new InsnNode(Opcodes.ISUB));
        pl.add(new VarInsnNode(Opcodes.ISTORE, 1));
        pl.add(pLoop);
        pl.add(fNew(pLoc, new Object[0]));
        pl.add(new VarInsnNode(Opcodes.ILOAD, 1));
        pl.add(new JumpInsnNode(Opcodes.IFLT, pDone));
        pl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pl.add(new VarInsnNode(Opcodes.ILOAD, 1));
        pl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        pl.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/item/ItemEntity"));
        pl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/item/ItemEntity", "isAlive", "()Z", false));
        pl.add(new JumpInsnNode(Opcodes.IFNE, pNext));
        pl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pl.add(new VarInsnNode(Opcodes.ILOAD, 1));
        pl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "remove", "(I)Ljava/lang/Object;", true));
        pl.add(new InsnNode(Opcodes.POP));
        pl.add(pNext);
        pl.add(fNew(pLoc, new Object[0]));
        pl.add(new IincInsnNode(1, -1));
        pl.add(new JumpInsnNode(Opcodes.GOTO, pLoop));
        pl.add(pDone);
        pl.add(fNew(pLoc, new Object[0]));
        pl.add(new InsnNode(Opcodes.RETURN));
        prune.instructions.add(pl);
        cn.methods.add(prune);

        // Replace `stream().filter().filter().toList()` (7 insns starting at stream()) with `aload_3; invokestatic oalgo$filterEntities`
        int sRep = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("stream")) {
                AbstractInsnNode i1 = nextReal(n);
                AbstractInsnNode i2 = i1 != null ? nextReal(i1) : null;
                AbstractInsnNode i3 = i2 != null ? nextReal(i2) : null;
                AbstractInsnNode i4 = i3 != null ? nextReal(i3) : null;
                AbstractInsnNode i5 = i4 != null ? nextReal(i4) : null;
                AbstractInsnNode i6 = i5 != null ? nextReal(i5) : null;
                if (i6 instanceof MethodInsnNode tl && tl.owner.equals("java/util/stream/Stream") && tl.name.equals("toList")) {
                    next = i6.getNext();
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BLACK_HOLE, "oalgo$filterEntities",
                            "(Ljava/util/List;Lcom/stal111/forbidden_arcanus/common/block/entity/BlackHoleBlockEntity;)Ljava/util/List;", false));
                    m.instructions.insertBefore(n, rep);
                    m.instructions.remove(n);
                    m.instructions.remove(i1);
                    m.instructions.remove(i2);
                    m.instructions.remove(i3);
                    m.instructions.remove(i4);
                    m.instructions.remove(i5);
                    m.instructions.remove(i6);
                    sRep++;
                    break;
                }
            }
            n = next;
        }
        require(sRep == 1, "BlackHoleBlockEntity stream pipeline not matched");

        // Replace `indy removeIf; invokeinterface List.removeIf; pop`
        int rRep = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof InvokeDynamicInsnNode indy) {
                AbstractInsnNode rm = nextReal(n);
                AbstractInsnNode pp = rm != null ? nextReal(rm) : null;
                if (rm instanceof MethodInsnNode rmi && rmi.owner.equals("java/util/List") && rmi.name.equals("removeIf")
                        && pp != null && pp.getOpcode() == Opcodes.POP) {
                    next = pp.getNext();
                    m.instructions.insertBefore(n, new MethodInsnNode(Opcodes.INVOKESTATIC, BLACK_HOLE, "oalgo$pruneDead",
                            "(Ljava/util/List;)V", false));
                    m.instructions.remove(n);
                    m.instructions.remove(rm);
                    m.instructions.remove(pp);
                    rRep++;
                    break;
                }
            }
            n = next;
        }
        require(rRep == 1, "BlackHoleBlockEntity removeIf not matched");
        return 1;
    }

    static int patchBreaker(ClassNode cn, boolean checkOnly) {
        MethodNode ctor = findMethod(cn, "<init>",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/entity/player/Player;Ljava/util/List;)V");
        MethodNode getOrCreate = findMethod(cn, "getOrCreate",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/entity/player/Player;)Lcom/stal111/forbidden_arcanus/common/item/modifier/DemolishingModifierBlockBreaker;");
        MethodNode checkPos = findMethod(cn, "checkPositions", "()Z");
        require(ctor != null && getOrCreate != null && checkPos != null, "DemolishingModifierBlockBreaker methods missing");
        if (!hasCall(ctor, "java/util/List", "stream") && hasMethod(cn, "oalgo$pruneStale", "(Ljava/util/Map;)V")) return 0;
        if (checkOnly) return 1;

        // 1. Replace <init> stream().collect(...) with plain HashMap loop helper
        if (!hasMethod(cn, "oalgo$buildIdMap", "(Ljava/util/List;Lnet/minecraft/world/entity/player/Player;)Ljava/util/Map;")) {
            MethodNode buildMap = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    "oalgo$buildIdMap", "(Ljava/util/List;Lnet/minecraft/world/entity/player/Player;)Ljava/util/Map;", null, null);
            InsnList bl = new InsnList();
            LabelNode lLoop = new LabelNode();
            LabelNode lDone = new LabelNode();
            bl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            bl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            bl.add(new VarInsnNode(Opcodes.ISTORE, 2));
            bl.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
            bl.add(new InsnNode(Opcodes.DUP));
            bl.add(new VarInsnNode(Opcodes.ILOAD, 2));
            bl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "(I)V", false));
            bl.add(new VarInsnNode(Opcodes.ASTORE, 3));
            bl.add(new VarInsnNode(Opcodes.ALOAD, 1));
            bl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "getRandom",
                    "()Lnet/minecraft/util/RandomSource;", false));
            bl.add(new VarInsnNode(Opcodes.ASTORE, 4));
            bl.add(new InsnNode(Opcodes.ICONST_0));
            bl.add(new VarInsnNode(Opcodes.ISTORE, 5));
            Object[] bLoc = new Object[]{"java/util/List", "net/minecraft/world/entity/player/Player", Opcodes.INTEGER,
                    "java/util/HashMap", "net/minecraft/util/RandomSource", Opcodes.INTEGER};
            bl.add(lLoop);
            bl.add(fNew(bLoc, new Object[0]));
            bl.add(new VarInsnNode(Opcodes.ILOAD, 5));
            bl.add(new VarInsnNode(Opcodes.ILOAD, 2));
            bl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            bl.add(new VarInsnNode(Opcodes.ALOAD, 3));
            bl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            bl.add(new VarInsnNode(Opcodes.ILOAD, 5));
            bl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            bl.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/BlockPos"));
            bl.add(new VarInsnNode(Opcodes.ALOAD, 4));
            bl.add(new IntInsnNode(Opcodes.SIPUSH, 5000));
            bl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/util/RandomSource", "nextInt", "(I)I", true));
            bl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            bl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "put",
                    "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            bl.add(new InsnNode(Opcodes.POP));
            bl.add(new IincInsnNode(5, 1));
            bl.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            bl.add(lDone);
            bl.add(fNew(bLoc, new Object[0]));
            bl.add(new VarInsnNode(Opcodes.ALOAD, 3));
            bl.add(new InsnNode(Opcodes.ARETURN));
            buildMap.instructions.add(bl);
            cn.methods.add(buildMap);
        }

        InsnList cl = new InsnList();
        cl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        cl.add(new FieldInsnNode(Opcodes.PUTFIELD, BREAKER, "level", "Lnet/minecraft/world/level/Level;"));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        cl.add(new FieldInsnNode(Opcodes.PUTFIELD, BREAKER, "pos", "Lnet/minecraft/core/BlockPos;"));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        cl.add(new FieldInsnNode(Opcodes.PUTFIELD, BREAKER, "state", "Lnet/minecraft/world/level/block/state/BlockState;"));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        cl.add(new FieldInsnNode(Opcodes.PUTFIELD, BREAKER, "player", "Lnet/minecraft/world/entity/player/Player;"));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        cl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BREAKER, "oalgo$buildIdMap",
                "(Ljava/util/List;Lnet/minecraft/world/entity/player/Player;)Ljava/util/Map;", false));
        cl.add(new FieldInsnNode(Opcodes.PUTFIELD, BREAKER, "idFromPos", "Ljava/util/Map;"));
        cl.add(new InsnNode(Opcodes.RETURN));
        ctor.instructions.clear();
        ctor.instructions.add(cl);
        ctor.localVariables = null;

        // 2. Add static oalgo$pruneStale(Map) to evict disconnected players / stale levels
        if (!hasMethod(cn, "oalgo$pruneStale", "(Ljava/util/Map;)V")) {
            MethodNode prune = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    "oalgo$pruneStale", "(Ljava/util/Map;)V", null, null);
            InsnList pl = new InsnList();
            LabelNode lRet = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lRemove = new LabelNode();
            LabelNode lKeep = new LabelNode();
            pl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            pl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
            pl.add(new JumpInsnNode(Opcodes.IFNE, lRet));
            pl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            pl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
            pl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
            pl.add(new VarInsnNode(Opcodes.ASTORE, 1));
            Object[] pLoc = new Object[]{"java/util/Map", "java/util/Iterator"};
            pl.add(lLoop);
            pl.add(fNew(pLoc, new Object[0]));
            pl.add(new VarInsnNode(Opcodes.ALOAD, 1));
            pl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            pl.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            pl.add(new VarInsnNode(Opcodes.ALOAD, 1));
            pl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            pl.add(new TypeInsnNode(Opcodes.CHECKCAST, BREAKER));
            pl.add(new VarInsnNode(Opcodes.ASTORE, 2));
            pl.add(new VarInsnNode(Opcodes.ALOAD, 2));
            pl.add(new FieldInsnNode(Opcodes.GETFIELD, BREAKER, "player", "Lnet/minecraft/world/entity/player/Player;"));
            pl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "isRemoved", "()Z", false));
            pl.add(new JumpInsnNode(Opcodes.IFNE, lRemove));
            pl.add(new VarInsnNode(Opcodes.ALOAD, 2));
            pl.add(new FieldInsnNode(Opcodes.GETFIELD, BREAKER, "level", "Lnet/minecraft/world/level/Level;"));
            pl.add(new VarInsnNode(Opcodes.ALOAD, 2));
            pl.add(new FieldInsnNode(Opcodes.GETFIELD, BREAKER, "player", "Lnet/minecraft/world/entity/player/Player;"));
            pl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "level", "()Lnet/minecraft/world/level/Level;", false));
            pl.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lKeep));
            pl.add(lRemove);
            pl.add(fNew(new Object[]{"java/util/Map", "java/util/Iterator", BREAKER}, new Object[0]));
            pl.add(new VarInsnNode(Opcodes.ALOAD, 1));
            pl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "remove", "()V", true));
            pl.add(lKeep);
            pl.add(fNew(pLoc, new Object[0]));
            pl.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            pl.add(lRet);
            pl.add(fNew(new Object[]{"java/util/Map"}, new Object[0]));
            pl.add(new InsnNode(Opcodes.RETURN));
            prune.instructions.add(pl);
            cn.methods.add(prune);

            // Call oalgo$pruneStale on the active map at top of getOrCreate
            InsnList pre = new InsnList();
            LabelNode lClient = new LabelNode();
            LabelNode lPruned = new LabelNode();
            pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
            pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
            pre.add(new JumpInsnNode(Opcodes.IFNE, lClient));
            pre.add(new FieldInsnNode(Opcodes.GETSTATIC, BREAKER, "ACTIVE_BREAKERS", "Ljava/util/Map;"));
            pre.add(new JumpInsnNode(Opcodes.GOTO, lPruned));
            pre.add(lClient);
            pre.add(fNew(new Object[]{
                    "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos",
                    "net/minecraft/world/level/block/state/BlockState", "net/minecraft/world/entity/player/Player"
            }, new Object[0]));
            pre.add(new FieldInsnNode(Opcodes.GETSTATIC, BREAKER, "ACTIVE_CLIENT_BREAKERS", "Ljava/util/Map;"));
            pre.add(lPruned);
            pre.add(fNew(new Object[]{
                    "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos",
                    "net/minecraft/world/level/block/state/BlockState", "net/minecraft/world/entity/player/Player"
            }, new Object[]{"java/util/Map"}));
            pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BREAKER, "oalgo$pruneStale", "(Ljava/util/Map;)V", false));
            getOrCreate.instructions.insert(pre);
        }

        // 3. Guard hasChunkAt(pos) before getBlockState(pos) in checkPositions()
        if (!hasCall(checkPos, "net/minecraft/world/level/Level", "hasChunkAt")) {
            InsnList cp = new InsnList();
            LabelNode lLoop = new LabelNode();
            LabelNode lRemove = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lCheckEmpty = new LabelNode();
            LabelNode lNonEmpty = new LabelNode();
            cp.add(new VarInsnNode(Opcodes.ALOAD, 0));
            cp.add(new FieldInsnNode(Opcodes.GETFIELD, BREAKER, "idFromPos", "Ljava/util/Map;"));
            cp.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
            cp.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
            cp.add(new VarInsnNode(Opcodes.ASTORE, 1));
            cp.add(lLoop);
            cp.add(fNew(new Object[]{BREAKER, "java/util/Iterator"}, new Object[0]));
            cp.add(new VarInsnNode(Opcodes.ALOAD, 1));
            cp.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            cp.add(new JumpInsnNode(Opcodes.IFEQ, lCheckEmpty));
            cp.add(new VarInsnNode(Opcodes.ALOAD, 1));
            cp.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            cp.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
            cp.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
            cp.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/BlockPos"));
            cp.add(new VarInsnNode(Opcodes.ASTORE, 2));
            cp.add(new VarInsnNode(Opcodes.ALOAD, 0));
            cp.add(new FieldInsnNode(Opcodes.GETFIELD, BREAKER, "level", "Lnet/minecraft/world/level/Level;"));
            cp.add(new VarInsnNode(Opcodes.ALOAD, 2));
            cp.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "hasChunkAt", "(Lnet/minecraft/core/BlockPos;)Z", false));
            cp.add(new JumpInsnNode(Opcodes.IFEQ, lRemove));
            cp.add(new VarInsnNode(Opcodes.ALOAD, 0));
            cp.add(new FieldInsnNode(Opcodes.GETFIELD, BREAKER, "level", "Lnet/minecraft/world/level/Level;"));
            cp.add(new VarInsnNode(Opcodes.ALOAD, 2));
            cp.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getBlockState",
                    "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
            cp.add(new VarInsnNode(Opcodes.ALOAD, 0));
            cp.add(new FieldInsnNode(Opcodes.GETFIELD, BREAKER, "state", "Lnet/minecraft/world/level/block/state/BlockState;"));
            cp.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "getBlock",
                    "()Lnet/minecraft/world/level/block/Block;", false));
            cp.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "is", "(Ljava/lang/Object;)Z", false));
            cp.add(new JumpInsnNode(Opcodes.IFNE, lNext));
            cp.add(lRemove);
            cp.add(fNew(new Object[]{BREAKER, "java/util/Iterator", "net/minecraft/core/BlockPos"}, new Object[0]));
            cp.add(new VarInsnNode(Opcodes.ALOAD, 1));
            cp.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "remove", "()V", true));
            cp.add(lNext);
            cp.add(fNew(new Object[]{BREAKER, "java/util/Iterator"}, new Object[0]));
            cp.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            cp.add(lCheckEmpty);
            cp.add(fNew(new Object[]{BREAKER, "java/util/Iterator"}, new Object[0]));
            cp.add(new VarInsnNode(Opcodes.ALOAD, 0));
            cp.add(new FieldInsnNode(Opcodes.GETFIELD, BREAKER, "idFromPos", "Ljava/util/Map;"));
            cp.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
            cp.add(new JumpInsnNode(Opcodes.IFEQ, lNonEmpty));
            cp.add(new VarInsnNode(Opcodes.ALOAD, 0));
            cp.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BREAKER, "stop", "()V", false));
            cp.add(new InsnNode(Opcodes.ICONST_0));
            cp.add(new InsnNode(Opcodes.IRETURN));
            cp.add(lNonEmpty);
            cp.add(fNew(new Object[]{BREAKER, "java/util/Iterator"}, new Object[0]));
            cp.add(new InsnNode(Opcodes.ICONST_1));
            cp.add(new InsnNode(Opcodes.IRETURN));
            checkPos.instructions.clear();
            checkPos.instructions.add(cp);
            checkPos.localVariables = null;
        }
        return 1;
    }

    static int patchScanner(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "getValidPositions",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/Direction;Ljava/util/function/Predicate;)Ljava/util/List;");
        require(m != null, "BlockScanner.getValidPositions missing");
        if (!hasCall(m, "net/minecraft/core/BlockPos", "betweenClosedStream")) return 0;
        if (checkOnly) return 1;
        InsnList il = new InsnList();
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/Direction", "get3DDataValue", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/Direction", "from3DDataValue", "(I)Lnet/minecraft/core/Direction;", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/Direction", "from3DDataValue", "(I)Lnet/minecraft/core/Direction;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SCANNER, "getCornerPositions",
                "(Lnet/minecraft/core/Direction;Lnet/minecraft/core/Direction;)Lcom/mojang/datafixers/util/Pair;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/datafixers/util/Pair", "getFirst", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/BlockPos"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/datafixers/util/Pair", "getSecond", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/BlockPos"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/BlockPos", "betweenClosed",
                "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;)Ljava/lang/Iterable;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Iterable", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        Object[] loopLoc = new Object[]{
                SCANNER, "net/minecraft/world/level/Level", "net/minecraft/core/Direction", "java/util/function/Predicate",
                Opcodes.INTEGER, "com/mojang/datafixers/util/Pair", "java/util/ArrayList", "java/util/Iterator"
        };
        il.add(lLoop);
        il.add(fNew(loopLoc, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/BlockPos"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SCANNER, "centerPos", "Lnet/minecraft/core/BlockPos;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "hasChunkAt", "(Lnet/minecraft/core/BlockPos;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getBlockState",
                "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Predicate", "test", "(Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "immutable", "()Lnet/minecraft/core/BlockPos;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lDone);
        il.add(fNew(loopLoc, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new InsnNode(Opcodes.ARETURN));
        m.instructions.clear();
        m.instructions.add(il);
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        return 1;
    }

    static int patchPlayerEvents(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "onPlayerTickPost", "(Lnet/neoforged/neoforge/event/tick/PlayerTickEvent$Post;)V");
        require(m != null, "PlayerEvents.onPlayerTickPost missing");
        boolean already = hasCall(m, PLAYER_EVENTS, "oalgo$hasModifier");
        if (already) return 0;
        require(hasCall(m, "com/stal111/forbidden_arcanus/common/item/modifier/ModifierHelper", "hasModifier"),
                "PlayerEvents.onPlayerTickPost missing ModifierHelper.hasModifier");
        if (checkOnly) return 1;

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$hasModifier",
                "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/level/Level;Lnet/minecraft/resources/ResourceKey;)Z", null, null);
        InsnList hl = new InsnList();
        LabelNode lNonEmpty = new LabelNode();
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        hl.add(new JumpInsnNode(Opcodes.IFEQ, lNonEmpty));
        hl.add(new InsnNode(Opcodes.ICONST_0));
        hl.add(new InsnNode(Opcodes.IRETURN));
        hl.add(lNonEmpty);
        hl.add(fNew(new Object[]{"net/minecraft/world/item/ItemStack", "net/minecraft/world/level/Level", "net/minecraft/resources/ResourceKey"}, new Object[0]));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "holderOrThrow",
                "(Lnet/minecraft/resources/ResourceKey;)Lnet/minecraft/core/Holder;", false));
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/stal111/forbidden_arcanus/common/item/modifier/ModifierHelper",
                "hasModifier", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/core/Holder;)Z", false));
        hl.add(new InsnNode(Opcodes.IRETURN));
        helper.instructions.add(hl);
        cn.methods.add(helper);

        int replaced = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/level/Level") && mi.name.equals("holderOrThrow")) {
                AbstractInsnNode hm = nextReal(n);
                if (hm instanceof MethodInsnNode hmi && hmi.owner.equals("com/stal111/forbidden_arcanus/common/item/modifier/ModifierHelper")
                        && hmi.name.equals("hasModifier")) {
                    next = hm.getNext();
                    m.instructions.insertBefore(n, new MethodInsnNode(Opcodes.INVOKESTATIC, PLAYER_EVENTS, "oalgo$hasModifier",
                            "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/level/Level;Lnet/minecraft/resources/ResourceKey;)Z", false));
                    m.instructions.remove(n);
                    m.instructions.remove(hm);
                    replaced++;
                }
            }
            n = next;
        }
        require(replaced == 2, "PlayerEvents.onPlayerTickPost expected 2 holderOrThrow+hasModifier pairs, got " + replaced);
        return 1;
    }

    static int patchResearchDesk(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "clientTick",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lcom/stal111/forbidden_arcanus/common/block/entity/desk/ResearchDeskBlockEntity;)V");
        require(m != null, "ResearchDeskBlockEntity.clientTick missing");
        if (!hasCall(m, "net/minecraft/world/phys/Vec3", "atCenterOf")) return 0;
        if (checkOnly) return 1;
        int repCenter = 0, repZ = 0, repX = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/phys/Vec3") && mi.name.equals("atCenterOf")) {
                AbstractInsnNode prev = prevReal(n);
                if (prev instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 1) {
                    m.instructions.insertBefore(n, new InsnNode(Opcodes.ACONST_NULL));
                    m.instructions.remove(prev);
                    m.instructions.remove(n);
                    repCenter++;
                }
            } else if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/phys/Vec3") && (mi.name.equals("z") || mi.name.equals("x"))) {
                AbstractInsnNode prev = prevReal(n);
                if (prev instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 5) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos",
                            mi.name.equals("z") ? "getZ" : "getX", "()I", false));
                    rep.add(new InsnNode(Opcodes.I2D));
                    rep.add(new LdcInsnNode(0.5d));
                    rep.add(new InsnNode(Opcodes.DADD));
                    m.instructions.insertBefore(prev, rep);
                    m.instructions.remove(prev);
                    m.instructions.remove(n);
                    if (mi.name.equals("z")) repZ++; else repX++;
                }
            }
            n = next;
        }
        require(repCenter == 1 && repZ == 1 && repX == 1,
                "ResearchDeskBlockEntity mismatch center=" + repCenter + " x=" + repX + " z=" + repZ);
        return 1;
    }

    static int patchEntry(String entry, byte[] bytes, boolean checkOnly, Map<String, byte[]> out) throws Exception {
        ClassNode cn = readClass(bytes);
        int rc = switch (cn.name) {
            case BLACK_HOLE -> patchBlackHole(cn, checkOnly);
            case ALLOY_SLOT -> patchAlloySlot(cn, checkOnly);
            case FLYING_LABEL -> patchFlyingLabelOverlay(cn, checkOnly);
            case BREAKER -> patchBreaker(cn, checkOnly);
            case SCANNER -> patchScanner(cn, checkOnly);
            case RITUAL_REQ -> patchRitualReq(cn, checkOnly);
            case ENHANCER_HANDLER -> patchEnhancerHandler(cn, checkOnly);
            case DARK_TRADER_AI -> patchDarkTraderAI(cn, checkOnly);
            case PLAYER_EVENTS -> patchPlayerEvents(cn, checkOnly);
            case RESEARCH_DESK -> patchResearchDesk(cn, checkOnly);
            case CREATIVE_TAB -> patchCreativeTab(cn, checkOnly);
            default -> throw new IllegalStateException("Unexpected class: " + cn.name);
        };
        if (rc == 1 && !checkOnly) {
            out.put(entry, writeClass(cn));
        }
        return rc;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        boolean checkOnly = mode.equals("check");
        int pending = 0, already = 0;
        Map<String, byte[]> out = new LinkedHashMap<>();
        for (Path p : Files.list(inDir).sorted().toList()) {
            if (!p.toString().endsWith(".class")) continue;
            byte[] data = Files.readAllBytes(p);
            String internal = new ClassReader(data).getClassName();
            int rc = patchEntry(internal + ".class", data, checkOnly, out);
            if (rc == 1) pending++;
            else if (rc == 0) already++;
            else require(false, "Unexpected rc=" + rc + " for " + internal);
        }
        if (!checkOnly) {
            Files.createDirectories(outDir);
            for (var e : out.entrySet()) {
                Path dest = outDir.resolve(e.getKey().replace('/', '_'));
                Files.write(dest, e.getValue());
            }
        }
        System.out.println("RESULT mode=" + mode + " pending=" + pending + " already=" + already + " written=" + out.size());
        if (checkOnly && pending > 0) System.exit(1);
    }
}
"""


def _compile_helper(work: Path, asm_cp: str) -> Path:
    src = work / "PatchForbiddenArcanusPerf.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    cls_dir = work / "helper_cls"
    cls_dir.mkdir(exist_ok=True)
    javac = find_java_tool("javac")
    cp = asm_cp
    res = subprocess.run([javac, "-cp", cp, "-d", str(cls_dir), str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")
    return cls_dir


def _run_helper(jar_path: Path, mode: str, work: Path) -> tuple[int, dict[str, bytes], str]:
    asm_jars = find_asm_paths()
    asm_cp = os.pathsep.join(str(p) for p in asm_jars)
    cls_dir = _compile_helper(work, asm_cp)
    in_dir = work / "in_cls"
    out_dir = work / "out_cls"
    in_dir.mkdir(exist_ok=True)
    with zipfile.ZipFile(jar_path, "r") as zf:
        for entry in TARGET_CLASSES:
            if entry not in zf.namelist():
                raise RuntimeError(f"PRECONDITION_FAIL: missing {entry} in {jar_path}")
            (in_dir / entry.replace("/", "_")).write_bytes(zf.read(entry))
    java = find_java_tool("java")
    res = subprocess.run(
        [java, "-cp", os.pathsep.join([str(cls_dir), asm_cp]), "PatchForbiddenArcanusPerf", mode, str(in_dir), str(out_dir)],
        capture_output=True,
        text=True,
    )
    out_map: dict[str, bytes] = {}
    if mode == "apply" and res.returncode == 0:
        for entry in TARGET_CLASSES:
            fp = out_dir / entry.replace("/", "_")
            if fp.exists():
                out_map[entry] = fp.read_bytes()
    return res.returncode, out_map, (res.stdout + res.stderr).strip()


def _stella_tag_replacements(jar_path: Path) -> tuple[int, dict[str, bytes]]:
    replacements: dict[str, bytes] = {}
    pending = 0
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for entry in STELLA_STONE_TAGS:
            if entry not in names:
                continue
            data = json.loads(zf.read(entry).decode("utf-8"))
            values = data.get("values")
            if isinstance(values, list) and STELLA_ID in values:
                data["values"] = [v for v in values if v != STELLA_ID]
                replacements[entry] = (json.dumps(data, indent=2) + "\n").encode("utf-8")
                pending += 1
    return pending, replacements


def check_jar(jar_path: Path) -> tuple[int, str]:
    with tempfile.TemporaryDirectory(prefix="fa_perf_chk_") as td:
        rc, _, msg = _run_helper(jar_path, "check", Path(td))
    tag_pending, _ = _stella_tag_replacements(jar_path)
    if tag_pending > 0:
        msg = f"{msg} tag_pending={tag_pending}"
        if rc == 0:
            rc = 1
    return rc, msg


def apply_jar(jar_path: Path) -> tuple[int, str]:
    with tempfile.TemporaryDirectory(prefix="fa_perf_app_") as td:
        rc, replacements, msg = _run_helper(jar_path, "apply", Path(td))
    if rc != 0:
        return rc, msg
    tag_pending, tag_repl = _stella_tag_replacements(jar_path)
    replacements.update(tag_repl)
    if tag_pending > 0:
        msg = f"{msg} tag_written={tag_pending}"
    if not replacements:
        return 0, f"ALREADY_PATCHED ({msg})"
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for zi in zin.infolist():
                    if is_signature_entry(zi.filename):
                        continue
                    data = replacements.get(zi.filename)
                    if data is None:
                        data = zin.read(zi.filename)
                    else:
                        zi = zipfile.ZipInfo(zi.filename, date_time=FIXED_ZIP_TIME)
                        zi.compress_type = zipfile.ZIP_DEFLATED
                    write_zip_entry(zout, zi, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()
    return 0, f"PATCHED ({msg})"


def self_test(src_jar: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="fa_perf_st_") as td:
        t1 = Path(td) / "a.jar"
        t2 = Path(td) / "b.jar"
        shutil.copy2(src_jar, t1)
        shutil.copy2(src_jar, t2)
        rc0, m0 = check_jar(t1)
        rc1, m1 = apply_jar(t1)
        sha1 = sha256_file(t1)
        rcc, mc = check_jar(t1)
        rc2, m2 = apply_jar(t1)
        sha2 = sha256_file(t1)
        rcb, mb = apply_jar(t2)
        shab = sha256_file(t2)
        verify_zip_integrity(t1)
        idem = sha1 == sha2
        det = sha1 == shab
        neg = rc0 == 1
        print(f"SELF_TEST r0=({rc0}) {m0}")
        print(f"SELF_TEST r1=({rc1}) {m1}")
        print(f"SELF_TEST chk=({rcc}) {mc}")
        print(f"SELF_TEST r2=({rc2}) {m2}")
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip=None SHA256={sha1}")
        if not (rc1 == 0 and rcc == 0 and rc2 == 0 and rcb == 0 and idem and det):
            return 1
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", type=Path)
    g.add_argument("--apply", type=Path)
    g.add_argument("--self-test", nargs="?", const=DEFAULT_JAR, type=Path)
    args = ap.parse_args()
    if args.check is not None:
        rc, msg = check_jar(args.check)
        print(msg)
        return rc
    if args.apply is not None:
        rc, msg = apply_jar(args.apply)
        print(msg)
        return rc
    return self_test(args.self_test)


if __name__ == "__main__":
    raise SystemExit(main())
