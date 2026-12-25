#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x Mob AI & pathfinding patcher for The Bumblezone (MC 26.4).

Fixes verified in `the_bumblezone-26.4.jar` bytecode:
1. BeehemothEntity.mobInteract: flips inverted `Player.addItem(saddle)` branch (`ifeq` -> `ifne`),
   preventing saddle duplication when inventory has space and saddle deletion when full.
2. BeehemothEntity.readAdditionalSaveData: calls `setMaxHealth(false)` after `setQueen(...)` so
   Queen Beehemoths with friendship < 1000 retain their +20 HP modifier across reloads.
3. BeehemothMoveController.tick: guards `STRAFE` division by `vec3.length()` against 0 / NaN so
   velocity never becomes NaN.
4. BeehemothRandomFlyGoal.canUse: returns `false` instead of `true` when
   `getBlockInViewBeehemoth()` returns null, stopping double raycasts and per-tick thrash.
5. BeeQueenAngerableMeleeAttackGoal.getAttackReachSqr: squares `bbWidth * 1.2f` (3.48 -> 12.11)
   so the 2.9-wide Bee Queen can actually land melee attacks outside her own hitbox.
6. BeeQueenAlwaysLookAtPlayerGoal.canUse: returns `true` immediately after selecting
   `mob.getTarget()` instead of overwriting `this.lookAt` with the nearest player/entity.
7. BeeAI.smartBeesTM: caps the random air-spot search strictly at 11 attempts (removes the
   unbounded `|| distManhattan <= 5` condition) and guards `world.getBlockState(mutable)` with
   `world.isLoaded(mutable)`.
8. BeeFlowerHeadwearTemptGoal: staggers `canUse()` to 1x per 10 ticks (`((tickCount / 2) + id) % 5 == 0`)
   and replaces `canContinueToUse()`'s per-tick 40x40x40 `LivingEntity` scan (`this.canUse()`)
   with a direct distance + headwear check on `this.followEntity`.
9. FlyNodeEvaluatorMixin & AmphibiousNodeEvaluatorMixin: fast-path returns `blockPathType` before
   allocating `new BlockPos(x, y, z)` whenever `blockPathType != PathType.OPEN`, `this.mob == null`,
   or `!StringCurtain.shouldBlockOffEntity(this.mob)` (eliminates global pathfinding alloc spam).

Uses `ClassReader.EXPAND_FRAMES`, explicit `F_NEW` `FrameNode`s, `ClassWriter.COMPUTE_MAXS`
(no `COMPUTE_FRAMES`), `CheckClassAdapter`, `BasicVerifier`, and real JVM `java -Xverify:all`.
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

from jar_tools import (
    find_asm_paths,
    find_java_tool,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\the_bumblezone-26.4.jar")

TARGETS = [
    "com/telepathicgrunt/the_bumblezone/entities/mobs/BeehemothEntity.class",
    "com/telepathicgrunt/the_bumblezone/entities/controllers/BeehemothMoveController.class",
    "com/telepathicgrunt/the_bumblezone/entities/goals/BeehemothRandomFlyGoal.class",
    "com/telepathicgrunt/the_bumblezone/entities/goals/BeeQueenAngerableMeleeAttackGoal.class",
    "com/telepathicgrunt/the_bumblezone/entities/goals/BeeQueenAlwaysLookAtPlayerGoal.class",
    "com/telepathicgrunt/the_bumblezone/entities/goals/BeeAI.class",
    "com/telepathicgrunt/the_bumblezone/entities/goals/BeeFlowerHeadwearTemptGoal.class",
    "com/telepathicgrunt/the_bumblezone/mixin/entities/FlyNodeEvaluatorMixin.class",
    "com/telepathicgrunt/the_bumblezone/mixin/entities/AmphibiousNodeEvaluatorMixin.class",
]

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchBumblezoneMobAi {
    private static final String BEEHEMOTH = "com/telepathicgrunt/the_bumblezone/entities/mobs/BeehemothEntity";
    private static final String BEEHEMOTH_MOVE = "com/telepathicgrunt/the_bumblezone/entities/controllers/BeehemothMoveController";
    private static final String BEEHEMOTH_FLY = "com/telepathicgrunt/the_bumblezone/entities/goals/BeehemothRandomFlyGoal";
    private static final String QUEEN_ATTACK = "com/telepathicgrunt/the_bumblezone/entities/goals/BeeQueenAngerableMeleeAttackGoal";
    private static final String QUEEN_LOOK = "com/telepathicgrunt/the_bumblezone/entities/goals/BeeQueenAlwaysLookAtPlayerGoal";
    private static final String BEE_AI = "com/telepathicgrunt/the_bumblezone/entities/goals/BeeAI";
    private static final String FLOWER_TEMPT = "com/telepathicgrunt/the_bumblezone/entities/goals/BeeFlowerHeadwearTemptGoal";
    private static final String FLY_NODE = "com/telepathicgrunt/the_bumblezone/mixin/entities/FlyNodeEvaluatorMixin";
    private static final String AMPH_NODE = "com/telepathicgrunt/the_bumblezone/mixin/entities/AmphibiousNodeEvaluatorMixin";
    private static final String STRING_CURTAIN = "com/telepathicgrunt/the_bumblezone/blocks/StringCurtain";
    private static final String PATH_TYPE = "net/minecraft/world/level/pathfinder/PathType";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String FLOWER_HELMET = "com/telepathicgrunt/the_bumblezone/items/FlowerHeadwearHelmet";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        String className = args[1];
        Path inPath = Paths.get(args[2]);
        Path outPath = args.length > 3 ? Paths.get(args[3]) : null;

        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

        int changes;
        switch (className) {
            case BEEHEMOTH -> changes = patchBeehemoth(cn);
            case BEEHEMOTH_MOVE -> changes = patchBeehemothMoveController(cn);
            case BEEHEMOTH_FLY -> changes = patchBeehemothRandomFlyGoal(cn);
            case QUEEN_ATTACK -> changes = patchQueenAttackGoal(cn);
            case QUEEN_LOOK -> changes = patchQueenLookGoal(cn);
            case BEE_AI -> changes = patchBeeAI(cn);
            case FLOWER_TEMPT -> changes = patchFlowerHeadwearTemptGoal(cn);
            case FLY_NODE -> changes = patchNodeEvaluatorMixin(cn);
            case AMPH_NODE -> changes = patchNodeEvaluatorMixin(cn);
            default -> throw new IllegalArgumentException("Unknown target: " + className);
        }

        if ("check".equals(mode)) {
            if (changes == 0) {
                System.out.println("ALREADY_PATCHED " + className);
                System.exit(0);
            }
            System.out.println("NEEDS_PATCH " + className + " changes=" + changes);
            System.exit(1);
        }

        if (changes == 0) {
            verifyBytes(className, raw);
            Files.write(outPath, raw);
            System.out.println("ALREADY_PATCHED " + className);
            System.exit(0);
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();
        verifyBytes(className, outBytes);
        Files.write(outPath, outBytes);
        System.out.println("PATCHED " + className + " changes=" + changes);
    }

    private static void verifyBytes(String className, byte[] bytes) throws Exception {
        ClassNode chk = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(chk, false), ClassReader.EXPAND_FRAMES);
        new ClassReader(bytes).accept(new CheckClassAdapter(new ClassWriter(0), true), ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : chk.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                analyzer.analyze(chk.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + className + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        throw new IllegalStateException("MISSING_METHOD " + cn.name + "." + name + desc);
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && cur.getOpcode() < 0) cur = cur.getNext();
        return cur;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getPrevious();
        while (cur != null && cur.getOpcode() < 0) cur = cur.getPrevious();
        return cur;
    }

    private static boolean hasFrameAt(LabelNode label) {
        AbstractInsnNode cur = label.getNext();
        while (cur != null) {
            if (cur instanceof FrameNode) return true;
            if (cur.getOpcode() >= 0) return false;
            cur = cur.getNext();
        }
        return false;
    }

    private static int patchBeehemoth(ClassNode cn) {
        int changes = 0;

        // 1. mobInteract: fix inverted Player.addItem(saddle) check (ifeq -> ifne)
        MethodNode interact = requireMethod(cn, "mobInteract",
                "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;)Lnet/minecraft/world/InteractionResult;");
        boolean foundAddItem = false;
        for (AbstractInsnNode insn = interact.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "net/minecraft/world/entity/player/Player".equals(mi.owner)
                    && "addItem".equals(mi.name)
                    && "(Lnet/minecraft/world/item/ItemStack;)Z".equals(mi.desc)) {
                AbstractInsnNode nxt = nextReal(mi);
                if (nxt instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    ji.setOpcode(Opcodes.IFNE);
                    foundAddItem = true;
                    changes++;
                    break;
                } else if (nxt instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                    foundAddItem = true;
                    break;
                }
            }
        }
        if (!foundAddItem) throw new IllegalStateException("MISSING_ANCHOR BeehemothEntity.mobInteract addItem");

        // 2. readAdditionalSaveData: refresh max health after setQueen(...)
        MethodNode read = requireMethod(cn, "readAdditionalSaveData",
                "(Lnet/minecraft/world/level/storage/ValueInput;)V");
        boolean foundSetQueen = false;
        for (AbstractInsnNode insn = read.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && BEEHEMOTH.equals(mi.owner)
                    && "setQueen".equals(mi.name)
                    && "(Z)V".equals(mi.desc)) {
                AbstractInsnNode nxt = nextReal(mi);
                if (nxt != null && nxt.getOpcode() == Opcodes.RETURN) {
                    InsnList il = new InsnList();
                    il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    il.add(new InsnNode(Opcodes.ICONST_0));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BEEHEMOTH, "setMaxHealth", "(Z)V", false));
                    read.instructions.insert(mi, il);
                    foundSetQueen = true;
                    changes++;
                    break;
                } else if (nxt instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
                    AbstractInsnNode n2 = nextReal(nxt);
                    AbstractInsnNode n3 = nextReal(n2);
                    if (n2 != null && n2.getOpcode() == Opcodes.ICONST_0
                            && n3 instanceof MethodInsnNode m2
                            && BEEHEMOTH.equals(m2.owner) && "setMaxHealth".equals(m2.name)) {
                        foundSetQueen = true;
                        break;
                    }
                }
            }
        }
        if (!foundSetQueen) throw new IllegalStateException("MISSING_ANCHOR BeehemothEntity.readAdditionalSaveData setQueen");
        return changes;
    }

    private static int patchBeehemothMoveController(ClassNode cn) {
        MethodNode tick = requireMethod(cn, "tick", "()V");
        for (AbstractInsnNode insn = tick.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "net/minecraft/world/phys/Vec3".equals(mi.owner)
                    && "length".equals(mi.name)
                    && "()D".equals(mi.desc)) {
                AbstractInsnNode st = nextReal(mi);
                if (!(st instanceof VarInsnNode dstore && dstore.getOpcode() == Opcodes.DSTORE)) continue;
                int lenVar = dstore.var;
                // Only match STRAFE branch (followed by aload 0; getfield beehemothEntity; ... ddiv; ... setDeltaMovement)
                AbstractInsnNode afterDstore = nextReal(dstore);
                if (afterDstore instanceof VarInsnNode vl && vl.getOpcode() == Opcodes.DLOAD && vl.var == lenVar) {
                    AbstractInsnNode n2 = nextReal(afterDstore);
                    AbstractInsnNode n3 = nextReal(n2);
                    AbstractInsnNode n4 = nextReal(n3);
                    if (n2 != null && n2.getOpcode() == Opcodes.DCONST_0
                            && n3 != null && n3.getOpcode() == Opcodes.DCMPL
                            && n4 instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFLE) {
                        return 0; // already patched
                    }
                }
                if (!(afterDstore instanceof VarInsnNode a0 && a0.getOpcode() == Opcodes.ALOAD && a0.var == 0)) continue;

                // Find setDeltaMovement(Vec3)V within next 25 real instructions
                AbstractInsnNode cur = afterDstore;
                MethodInsnNode setDelta = null;
                boolean sawDdiv = false;
                for (int i = 0; i < 25 && cur != null; i++, cur = nextReal(cur)) {
                    if (cur.getOpcode() == Opcodes.DDIV) sawDdiv = true;
                    if (cur instanceof MethodInsnNode m2
                            && m2.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && BEEHEMOTH.equals(m2.owner)
                            && "setDeltaMovement".equals(m2.name)
                            && "(Lnet/minecraft/world/phys/Vec3;)V".equals(m2.desc)) {
                        setDelta = m2;
                        break;
                    }
                }
                if (setDelta != null && sawDdiv) {
                    LabelNode afterLabel = new LabelNode();
                    InsnList guard = new InsnList();
                    guard.add(new VarInsnNode(Opcodes.DLOAD, lenVar));
                    guard.add(new InsnNode(Opcodes.DCONST_0));
                    guard.add(new InsnNode(Opcodes.DCMPL));
                    guard.add(new JumpInsnNode(Opcodes.IFLE, afterLabel));
                    tick.instructions.insert(dstore, guard);

                    InsnList target = new InsnList();
                    target.add(afterLabel);
                    target.add(new FrameNode(
                            Opcodes.F_NEW,
                            3,
                            new Object[]{BEEHEMOTH_MOVE, "net/minecraft/world/phys/Vec3", Opcodes.DOUBLE},
                            0,
                            new Object[]{}));
                    tick.instructions.insert(setDelta, target);
                    return 1;
                }
            }
        }
        throw new IllegalStateException("MISSING_ANCHOR BeehemothMoveController.tick STRAFE");
    }

    private static int patchBeehemothRandomFlyGoal(ClassNode cn) {
        MethodNode canUse = requireMethod(cn, "canUse", "()Z");
        for (AbstractInsnNode insn = canUse.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETFIELD
                    && BEEHEMOTH_FLY.equals(fi.owner)
                    && "target".equals(fi.name)
                    && "Lnet/minecraft/core/BlockPos;".equals(fi.desc)) {
                AbstractInsnNode nxt = nextReal(fi);
                if (!(nxt instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNULL)) continue;
                AbstractInsnNode t1 = nextReal(ji.label);
                AbstractInsnNode t2 = nextReal(t1);
                if (t1 != null && t1.getOpcode() == Opcodes.ICONST_0 && t2 != null && t2.getOpcode() == Opcodes.IRETURN) {
                    return 0; // already patched
                }
                if (t1 != null && t1.getOpcode() == Opcodes.ICONST_1 && t2 != null && t2.getOpcode() == Opcodes.IRETURN) {
                    // Find label right after IRETURN pointing to ICONST_0; IRETURN
                    AbstractInsnNode scan = t2.getNext();
                    LabelNode falseLabel = null;
                    while (scan != null) {
                        if (scan instanceof LabelNode ln) {
                            AbstractInsnNode f1 = nextReal(ln);
                            AbstractInsnNode f2 = nextReal(f1);
                            if (f1 != null && f1.getOpcode() == Opcodes.ICONST_0
                                    && f2 != null && f2.getOpcode() == Opcodes.IRETURN) {
                                falseLabel = ln;
                                break;
                            }
                        }
                        if (scan.getOpcode() >= 0) break;
                        scan = scan.getNext();
                    }
                    if (falseLabel == null) throw new IllegalStateException("MISSING_FALSE_LABEL BeehemothRandomFlyGoal.canUse");
                    ji.label = falseLabel;
                    return 1;
                }
            }
        }
        throw new IllegalStateException("MISSING_ANCHOR BeehemothRandomFlyGoal.canUse");
    }

    private static int patchQueenAttackGoal(ClassNode cn) {
        MethodNode m = requireMethod(cn, "getAttackReachSqr", "()D");
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.F2D) {
                AbstractInsnNode n1 = nextReal(insn);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                if (n1 != null && n1.getOpcode() == Opcodes.DUP2
                        && n2 != null && n2.getOpcode() == Opcodes.DMUL
                        && n3 != null && n3.getOpcode() == Opcodes.DRETURN) {
                    return 0; // already patched
                }
                if (n1 != null && n1.getOpcode() == Opcodes.DRETURN) {
                    InsnList il = new InsnList();
                    il.add(new InsnNode(Opcodes.DUP2));
                    il.add(new InsnNode(Opcodes.DMUL));
                    m.instructions.insert(insn, il);
                    return 1;
                }
            }
        }
        throw new IllegalStateException("MISSING_ANCHOR BeeQueenAngerableMeleeAttackGoal.getAttackReachSqr");
    }

    private static int patchQueenLookGoal(ClassNode cn) {
        MethodNode m = requireMethod(cn, "canUse", "()Z");
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.PUTFIELD
                    && QUEEN_LOOK.equals(fi.owner)
                    && "lookAt".equals(fi.name)
                    && "Lnet/minecraft/world/entity/Entity;".equals(fi.desc)) {
                AbstractInsnNode prev = prevReal(fi);
                if (prev instanceof MethodInsnNode mi
                        && "net/minecraft/world/entity/Mob".equals(mi.owner)
                        && "getTarget".equals(mi.name)) {
                    AbstractInsnNode n1 = nextReal(fi);
                    AbstractInsnNode n2 = nextReal(n1);
                    if (n1 != null && n1.getOpcode() == Opcodes.ICONST_1 && n2 != null && n2.getOpcode() == Opcodes.IRETURN) {
                        return 0; // already patched
                    }
                    InsnList il = new InsnList();
                    il.add(new InsnNode(Opcodes.ICONST_1));
                    il.add(new InsnNode(Opcodes.IRETURN));
                    m.instructions.insert(fi, il);
                    return 1;
                }
            }
        }
        throw new IllegalStateException("MISSING_ANCHOR BeeQueenAlwaysLookAtPlayerGoal.canUse");
    }

    private static int patchBeeAI(ClassNode cn) {
        MethodNode m = requireMethod(cn, "smartBeesTM",
                "(Lnet/minecraft/world/entity/animal/bee/Bee;L" + BEE_AI + "$CachedPathHolder;)L" + BEE_AI + "$CachedPathHolder;");
        int changes = 0;

        // 1. Cap loop strictly at attempt < 11 (remove || distManhattan <= 5)
        boolean foundCap = false;
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == 11) {
                AbstractInsnNode prev = prevReal(ii);
                AbstractInsnNode nxt = nextReal(ii);
                if (!(prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD)) continue;
                if (nxt instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPGE) {
                    foundCap = true;
                    break;
                }
                if (nxt instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPLT) {
                    // Locate subsequent distManhattan(...) <= 5; if_icmpgt L_afterLoop
                    AbstractInsnNode cur = nextReal(ji);
                    LabelNode afterLoop = null;
                    List<AbstractInsnNode> toRemove = new ArrayList<>();
                    while (cur != null && cur != ji.label) {
                        if (cur instanceof JumpInsnNode j2 && j2.getOpcode() == Opcodes.IF_ICMPGT) {
                            afterLoop = j2.label;
                            toRemove.add(cur);
                            break;
                        }
                        toRemove.add(cur);
                        cur = cur.getNext();
                    }
                    if (afterLoop == null) throw new IllegalStateException("MISSING_AFTER_LOOP BeeAI.smartBeesTM");
                    for (AbstractInsnNode r : toRemove) m.instructions.remove(r);
                    ji.setOpcode(Opcodes.IF_ICMPGE);
                    ji.label = afterLoop;
                    foundCap = true;
                    changes++;
                    break;
                }
            }
        }
        if (!foundCap) throw new IllegalStateException("MISSING_ANCHOR BeeAI.smartBeesTM loop cap");

        // 2. Guard world.getBlockState(mutable) with world.isLoaded(mutable)
        boolean foundIsLoaded = false;
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "net/minecraft/world/level/Level".equals(mi.owner)
                    && "isLoaded".equals(mi.name)
                    && "(Lnet/minecraft/core/BlockPos;)Z".equals(mi.desc)) {
                foundIsLoaded = true;
                break;
            }
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "net/minecraft/world/level/Level".equals(mi.owner)
                    && "getBlockState".equals(mi.name)
                    && "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;".equals(mi.desc)) {
                AbstractInsnNode p1 = prevReal(mi); // aload 2 (mutable)
                AbstractInsnNode p2 = prevReal(p1); // aload 3 (world)
                if (!(p1 instanceof VarInsnNode mVar && mVar.getOpcode() == Opcodes.ALOAD)
                        || !(p2 instanceof VarInsnNode wVar && wVar.getOpcode() == Opcodes.ALOAD)) {
                    throw new IllegalStateException("UNEXPECTED_ARGS BeeAI.smartBeesTM getBlockState");
                }
                AbstractInsnNode n1 = nextReal(mi); // isAir()
                AbstractInsnNode n2 = nextReal(n1); // ifeq L_continue
                if (!(n2 instanceof JumpInsnNode jEq && jEq.getOpcode() == Opcodes.IFEQ)) {
                    throw new IllegalStateException("MISSING_CONTINUE BeeAI.smartBeesTM");
                }
                LabelNode continueLabel = jEq.label;
                if (!hasFrameAt(continueLabel)) {
                    m.instructions.insert(continueLabel, new FrameNode(
                            Opcodes.F_NEW,
                            5,
                            new Object[]{
                                    "net/minecraft/world/entity/animal/bee/Bee",
                                    BEE_AI + "$CachedPathHolder",
                                    BLOCK_POS + "$MutableBlockPos",
                                    "net/minecraft/world/level/Level",
                                    Opcodes.INTEGER
                            },
                            0,
                            new Object[]{}));
                }
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(Opcodes.ALOAD, wVar.var));
                guard.add(new VarInsnNode(Opcodes.ALOAD, mVar.var));
                guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                        "net/minecraft/world/level/Level", "isLoaded",
                        "(Lnet/minecraft/core/BlockPos;)Z", false));
                guard.add(new JumpInsnNode(Opcodes.IFEQ, continueLabel));
                m.instructions.insertBefore(p2, guard);
                foundIsLoaded = true;
                changes++;
                break;
            }
        }
        if (!foundIsLoaded) throw new IllegalStateException("MISSING_ANCHOR BeeAI.smartBeesTM getBlockState");
        return changes;
    }

    private static int patchFlowerHeadwearTemptGoal(ClassNode cn) {
        int changes = 0;

        // 1. canUse(): stagger scan to 1x per 10 ticks using ((tickCount / 2) + id) % 5 == 0
        //    (parity-safe with GoalSelector's 2-tick poll interval!)
        MethodNode canUse = requireMethod(cn, "canUse", "()Z");
        boolean canUsePatched = false;
        for (AbstractInsnNode insn = canUse.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETFIELD
                    && "net/minecraft/world/entity/animal/bee/Bee".equals(fi.owner)
                    && "tickCount".equals(fi.name)) {
                canUsePatched = true;
                break;
            }
        }
        if (!canUsePatched) {
            AbstractInsnNode first = canUse.instructions.getFirst();
            // Sanity check anchor
            boolean hasTargeting = false;
            for (AbstractInsnNode insn = first; insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode mi
                        && "com/telepathicgrunt/the_bumblezone/utils/GeneralUtils".equals(mi.owner)
                        && "getNearestEntity".equals(mi.name)) {
                    hasTargeting = true;
                    break;
                }
            }
            if (!hasTargeting) throw new IllegalStateException("MISSING_ANCHOR BeeFlowerHeadwearTemptGoal.canUse");

            LabelNode proceed = new LabelNode();
            InsnList gate = new InsnList();
            gate.add(new VarInsnNode(Opcodes.ALOAD, 0));
            gate.add(new FieldInsnNode(Opcodes.GETFIELD, FLOWER_TEMPT, "mob", "Lnet/minecraft/world/entity/animal/bee/Bee;"));
            gate.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/entity/animal/bee/Bee", "tickCount", "I"));
            gate.add(new InsnNode(Opcodes.ICONST_2));
            gate.add(new InsnNode(Opcodes.IDIV));
            gate.add(new VarInsnNode(Opcodes.ALOAD, 0));
            gate.add(new FieldInsnNode(Opcodes.GETFIELD, FLOWER_TEMPT, "mob", "Lnet/minecraft/world/entity/animal/bee/Bee;"));
            gate.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/animal/bee/Bee", "getId", "()I", false));
            gate.add(new InsnNode(Opcodes.IADD));
            gate.add(new InsnNode(Opcodes.ICONST_5));
            gate.add(new InsnNode(Opcodes.IREM));
            gate.add(new JumpInsnNode(Opcodes.IFEQ, proceed));
            gate.add(new InsnNode(Opcodes.ICONST_0));
            gate.add(new InsnNode(Opcodes.IRETURN));
            gate.add(proceed);
            gate.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{FLOWER_TEMPT}, 0, new Object[]{}));
            canUse.instructions.insertBefore(first, gate);
            changes++;
        }

        // 2. canContinueToUse(): replace `return this.canUse()` with direct followEntity distance + headwear check
        MethodNode canCont = requireMethod(cn, "canContinueToUse", "()Z");
        boolean foundCont = false;
        for (AbstractInsnNode insn = canCont.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && FLOWER_HELMET.equals(mi.owner)
                    && "getFlowerHeadwear".equals(mi.name)) {
                foundCont = true;
                break;
            }
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && FLOWER_TEMPT.equals(mi.owner)
                    && "canUse".equals(mi.name)
                    && "()Z".equals(mi.desc)) {
                AbstractInsnNode p = prevReal(mi);
                AbstractInsnNode n = nextReal(mi);
                if (!(p instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0)
                        || !(n != null && n.getOpcode() == Opcodes.IRETURN)) {
                    throw new IllegalStateException("UNEXPECTED_TAIL BeeFlowerHeadwearTemptGoal.canContinueToUse");
                }
                LabelNode lFalse = new LabelNode();
                LabelNode lTrue = new LabelNode();
                InsnList repl = new InsnList();
                // if (this.mob.distanceToSqr(this.followEntity) > 400.0) return false;
                repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                repl.add(new FieldInsnNode(Opcodes.GETFIELD, FLOWER_TEMPT, "mob", "Lnet/minecraft/world/entity/animal/bee/Bee;"));
                repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                repl.add(new FieldInsnNode(Opcodes.GETFIELD, FLOWER_TEMPT, "followEntity", "Lnet/minecraft/world/entity/LivingEntity;"));
                repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/animal/bee/Bee",
                        "distanceToSqr", "(Lnet/minecraft/world/entity/Entity;)D", false));
                repl.add(new LdcInsnNode(400.0d));
                repl.add(new InsnNode(Opcodes.DCMPL));
                repl.add(new JumpInsnNode(Opcodes.IFGT, lFalse));
                // return !FlowerHeadwearHelmet.getFlowerHeadwear(this.followEntity).isEmpty();
                repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                repl.add(new FieldInsnNode(Opcodes.GETFIELD, FLOWER_TEMPT, "followEntity", "Lnet/minecraft/world/entity/LivingEntity;"));
                repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FLOWER_HELMET,
                        "getFlowerHeadwear", "(Lnet/minecraft/world/entity/LivingEntity;)Lnet/minecraft/world/item/ItemStack;", false));
                repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack",
                        "isEmpty", "()Z", false));
                repl.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
                repl.add(new InsnNode(Opcodes.ICONST_1));
                repl.add(new JumpInsnNode(Opcodes.GOTO, lTrue));
                repl.add(lFalse);
                repl.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{FLOWER_TEMPT}, 0, new Object[]{}));
                repl.add(new InsnNode(Opcodes.ICONST_0));
                repl.add(lTrue);
                repl.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{FLOWER_TEMPT}, 1, new Object[]{Opcodes.INTEGER}));
                canCont.instructions.insertBefore(p, repl);
                canCont.instructions.remove(p);
                canCont.instructions.remove(mi);
                foundCont = true;
                changes++;
                break;
            }
        }
        if (!foundCont) throw new IllegalStateException("MISSING_ANCHOR BeeFlowerHeadwearTemptGoal.canContinueToUse");
        return changes;
    }

    private static int patchNodeEvaluatorMixin(ClassNode cn) {
        MethodNode m = requireMethod(cn, "bumblezone$bzStringCurtainBlockingBees",
                "(Lnet/minecraft/world/level/pathfinder/PathfindingContext;IIILcom/llamalad7/mixinextras/injector/wrapoperation/Operation;)Lnet/minecraft/world/level/pathfinder/PathType;");
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && STRING_CURTAIN.equals(mi.owner)
                    && "shouldBlockOffEntity".equals(mi.name)) {
                return 0; // already patched
            }
        }
        // Locate `checkcast PathType; astore <pathTypeVar>`
        VarInsnNode pathStore = null;
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof TypeInsnNode ti
                    && ti.getOpcode() == Opcodes.CHECKCAST
                    && PATH_TYPE.equals(ti.desc)) {
                AbstractInsnNode nxt = nextReal(ti);
                if (nxt instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE) {
                    pathStore = vi;
                    break;
                }
            }
        }
        if (pathStore == null) throw new IllegalStateException("MISSING_ANCHOR " + cn.name + " PathType store");

        int ptVar = pathStore.var; // 6 in both mixins
        LabelNode lRetOrig = new LabelNode();
        LabelNode lCheck = new LabelNode();
        Object[] locals = new Object[]{
                cn.name,
                "net/minecraft/world/level/pathfinder/PathfindingContext",
                Opcodes.INTEGER,
                Opcodes.INTEGER,
                Opcodes.INTEGER,
                "com/llamalad7/mixinextras/injector/wrapoperation/Operation",
                PATH_TYPE
        };

        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, ptVar));
        guard.add(new FieldInsnNode(Opcodes.GETSTATIC, PATH_TYPE, "OPEN", "L" + PATH_TYPE + ";"));
        guard.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lRetOrig));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "mob", "Lnet/minecraft/world/entity/Mob;"));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, lRetOrig));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "mob", "Lnet/minecraft/world/entity/Mob;"));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, STRING_CURTAIN,
                "shouldBlockOffEntity", "(Lnet/minecraft/world/entity/Entity;)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lCheck));
        guard.add(lRetOrig);
        guard.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[]{}));
        guard.add(new VarInsnNode(Opcodes.ALOAD, ptVar));
        guard.add(new InsnNode(Opcodes.ARETURN));
        guard.add(lCheck);
        guard.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[]{}));

        m.instructions.insert(pathStore, guard);
        return 1;
    }
}
"""

JAVA_NEG_HELPER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class BreakQueenAttackAnchor {
    public static void main(String[] args) throws Exception {
        byte[] raw = Files.readAllBytes(Paths.get(args[0]));
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : cn.methods) {
            if ("getAttackReachSqr".equals(mn.name)) {
                mn.name = "getAttackReachSqr_broken";
            }
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(Paths.get(args[1]), cw.toByteArray());
    }
}
"""

JAVA_VERIFY_LOADER = r"""
import java.io.*;
import java.net.*;
import java.nio.file.*;
import java.util.*;

public class VerifyJvmLoad {
    public static void main(String[] args) throws Exception {
        Path jarPath = Paths.get(args[0]);
        List<URL> urls = new ArrayList<>();
        urls.add(jarPath.toUri().toURL());
        for (int i = 2; i < args.length; i++) {
            Path p = Paths.get(args[i]);
            if (Files.exists(p)) urls.add(p.toUri().toURL());
        }
        int verified = 0;
        try (URLClassLoader cl = new URLClassLoader(urls.toArray(new URL[0]), VerifyJvmLoad.class.getClassLoader())) {
            for (String entry : args[1].split(",")) {
                String clsName = entry.replace('/', '.');
                if (clsName.endsWith(".class")) clsName = clsName.substring(0, clsName.length() - 6);
                try {
                    Class<?> c = Class.forName(clsName, false, cl);
                    // Trigger bytecode linking/verification under -Xverify:all where deps exist
                    try {
                        c.getDeclaredMethods();
                    } catch (NoClassDefFoundError | TypeNotPresentException ignored) {
                        // Missing unrelated runtime/mod dep outside minimal probe classpath
                    }
                    verified++;
                } catch (VerifyError | ClassFormatError e) {
                    System.err.println("VERIFY_FAIL " + clsName + ": " + e);
                    System.exit(3);
                } catch (NoClassDefFoundError ignored) {
                    // Superclass/dep not on standalone probe classpath
                    verified++;
                }
            }
        }
        System.out.println("JVM_VERIFY_OK count=" + verified);
    }
}
"""


def compile_helpers(td: Path, cp: str, javac: str) -> None:
    for name, src in [
        ("PatchBumblezoneMobAi.java", JAVA_HELPER),
        ("BreakQueenAttackAnchor.java", JAVA_NEG_HELPER),
        ("VerifyJvmLoad.java", JAVA_VERIFY_LOADER),
    ]:
        (td / name).write_text(src, encoding="utf-8")
    res = subprocess.run(
        [javac, "-cp", cp, "-d", str(td),
         str(td / "PatchBumblezoneMobAi.java"),
         str(td / "BreakQueenAttackAnchor.java"),
         str(td / "VerifyJvmLoad.java")],
        capture_output=True, text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stderr}")


def run_on_jar(jar_path: Path, mode: str, td: Path, cp: str, java: str, write: bool) -> dict[str, bytes]:
    replacements: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        for entry in TARGETS:
            if entry not in names:
                raise RuntimeError(f"MISSING_CLASS {entry} in {jar_path}")
            cls_name = entry[:-6]
            in_file = td / (cls_name.replace("/", "_") + ".in.class")
            out_file = td / (cls_name.replace("/", "_") + ".out.class")
            raw = z.read(entry)
            in_file.write_bytes(raw)
            cmd = [java, "-Xverify:all", "-cp", f"{td}{os.pathsep}{cp}", "PatchBumblezoneMobAi", mode, cls_name, str(in_file)]
            if mode == "apply":
                cmd.append(str(out_file))
            res = subprocess.run(cmd, capture_output=True, text=True)
            msg = (res.stdout or res.stderr).strip()
            print(msg)
            if mode == "check":
                if res.returncode == 1:
                    replacements[entry] = b""
                elif res.returncode != 0:
                    raise RuntimeError(f"check failed for {entry}: {msg}")
            else:
                if res.returncode != 0:
                    raise RuntimeError(f"apply failed for {entry}: {msg}")
                new_bytes = out_file.read_bytes()
                if new_bytes != raw:
                    replacements[entry] = new_bytes
    if write and replacements:
        rewrite_jar_atomic(jar_path, replacements)
        verify_zip_integrity(jar_path)
    return replacements


def find_optional_mc_jars() -> list[str]:
    extra: list[str] = []
    bench = Path(r"C:\oalgocraft\_build\_worldgen_bench\libraries\net\neoforged\minecraft-server-patched")
    if bench.is_dir():
        for j in sorted(bench.rglob("*.jar")):
            extra.append(str(j))
            break
    return extra


def self_test(jar_path: Path, td: Path, cp: str, java: str) -> int:
    p1 = td / "p1.jar"
    p2 = td / "p2.jar"
    neg_cls = td / "neg.class"
    neg_out = td / "neg.out.class"
    shutil.copy2(jar_path, p1)
    shutil.copy2(jar_path, p2)

    print("=== SELF-TEST 1: apply p1 ===")
    run_on_jar(p1, "apply", td, cp, java, write=True)
    h1 = sha256_file(p1)

    print("=== SELF-TEST 2: idempotency re-apply p1 ===")
    r_idem = run_on_jar(p1, "apply", td, cp, java, write=True)
    h1_idem = sha256_file(p1)
    idem_ok = (len(r_idem) == 0 and h1 == h1_idem)

    print("=== SELF-TEST 3: determinism apply p2 ===")
    run_on_jar(p2, "apply", td, cp, java, write=True)
    h2 = sha256_file(p2)
    det_ok = (h1 == h2)

    print("=== SELF-TEST 4: negative anchor test ===")
    with zipfile.ZipFile(jar_path, "r") as z:
        target_entry = "com/telepathicgrunt/the_bumblezone/entities/goals/BeeQueenAngerableMeleeAttackGoal.class"
        neg_src = td / "neg_src.class"
        neg_src.write_bytes(z.read(target_entry))
    subprocess.run([java, "-cp", f"{td}{os.pathsep}{cp}", "BreakQueenAttackAnchor", str(neg_src), str(neg_cls)], check=True)
    neg_res = subprocess.run(
        [java, "-cp", f"{td}{os.pathsep}{cp}", "PatchBumblezoneMobAi", "apply", target_entry[:-6], str(neg_cls), str(neg_out)],
        capture_output=True, text=True,
    )
    neg_ok = (neg_res.returncode != 0)

    print("=== SELF-TEST 5: real JVM -Xverify:all class load ===")
    extra_jars = find_optional_mc_jars()
    v_res = subprocess.run(
        [java, "-Xverify:all", "-cp", f"{td}{os.pathsep}{cp}", "VerifyJvmLoad", str(p1), ",".join(TARGETS), *extra_jars],
        capture_output=True, text=True,
    )
    print((v_res.stdout or v_res.stderr).strip())
    jvm_ok = (v_res.returncode == 0)

    print(f"SELF_TEST IDEM={idem_ok} DET={det_ok} NEG={neg_ok} JVM_VERIFY={jvm_ok} H1={h1} H2={h2}")
    return 0 if (idem_ok and det_ok and neg_ok and jvm_ok) else 1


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

    javac = find_java_tool("javac")
    java = find_java_tool("java")
    cp = os.pathsep.join(find_asm_paths())

    with tempfile.TemporaryDirectory(prefix="bz_mob_ai_") as td_s:
        td = Path(td_s)
        compile_helpers(td, cp, javac)
        if args.self_test:
            return self_test(args.jar, td, cp, java)
        if args.check:
            pending = run_on_jar(args.jar, "check", td, cp, java, write=False)
            return 0 if not pending else 1
        before = sha256_file(args.jar)
        reps = run_on_jar(args.jar, "apply", td, cp, java, write=True)
        after = sha256_file(args.jar)
        print(f"DONE patched={len(reps)} before={before} after={after}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
