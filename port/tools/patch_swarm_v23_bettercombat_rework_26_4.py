#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for BetterCombat-Suite-26.4.jar (Slice 8 rework).

Fixes and optimizations:
1. net/bettercombat/logic/PlayerAttackHelper:
   - Bug fix in evaluateCondition (OFF_HAND_SHIELD case): previously checked
     `if (offhand != null) return true; return offhand.getItem() instanceof ShieldItem;`
     (returning true for ANY non-null ItemStack including EMPTY and NPE'ing on null).
     Fixed to `if (offhand == null) return false; return offhand.getItem() instanceof ShieldItem;`.
   - evaluateConditions: replace Arrays.stream(conditions).allMatch(...) with zero-alloc loop.
     It returns true for null: attacks without conditions have no array.
   - selectAttack: replace Arrays.stream(attacks).filter(...).toArray(...) with zero-alloc
     two-pass array filter (reuses original array when all attacks match).
2. net/bettercombat/client/collision/TargetFinder (+ CollisionFilter, RadialFilter):
   - getInitialTargets: replace stream().filter().collect(toList()) with indexed loop.
   - CollisionFilter.filter & RadialFilter.filter: replace stream().filter().collect(toList())
     with indexed loops.
3. net/bettercombat/client/ClientNetwork:
   - lambda$handleAttackSound$0: guard mc.level == null and soundEvent == null before
     playLocalSound to eliminate NPE + printStackTrace spam.
   - lambda$handleAttackAnimation$0: guard mc.level == null and cache
     Platform.isModLoaded("replaymod") in static Boolean field.
4. net/bettercombat/utils/SoundHelper:
   - playSound: guard soundEvent == null before soundEvent.getRange(...) to eliminate
     NPE + System.out.println + printStackTrace spam on unregistered sounds.

Preserves prior patches (p2l NeoForgePlayerAttachments, v23_perf_wcwt_bettercombat
LivingEntityMixin & WeaponRegistry).
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_classpath, find_java_tools, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\BetterCombat-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
MARKER_ENTRY = "META-INF/oalgo-v23-bettercombat-rework-26.4.marker"
MARKER_VALUE = b"v23-bettercombat-rework-1\n"

TARGETS = (
    "net/bettercombat/logic/PlayerAttackHelper.class",
    "net/bettercombat/client/collision/TargetFinder.class",
    "net/bettercombat/client/collision/TargetFinder$CollisionFilter.class",
    "net/bettercombat/client/collision/TargetFinder$RadialFilter.class",
    "net/bettercombat/client/ClientNetwork.class",
    "net/bettercombat/utils/SoundHelper.class",
)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchBetterCombatRework {
    static final String PAH = "net/bettercombat/logic/PlayerAttackHelper";
    static final String ATTACK = "net/bettercombat/api/WeaponAttributes$Attack";
    static final String COND = "net/bettercombat/api/WeaponAttributes$Condition";
    static final String PLAYER = "net/minecraft/world/entity/player/Player";
    static final String ENTITY = "net/minecraft/world/entity/Entity";
    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    static final String SHIELD_ITEM = "net/minecraft/world/item/ShieldItem";
    static final String TF = "net/bettercombat/client/collision/TargetFinder";
    static final String TF_CF = "net/bettercombat/client/collision/TargetFinder$CollisionFilter";
    static final String TF_RF = "net/bettercombat/client/collision/TargetFinder$RadialFilter";
    static final String CN = "net/bettercombat/client/ClientNetwork";
    static final String SH = "net/bettercombat/utils/SoundHelper";
    static final String MC = "net/minecraft/client/Minecraft";
    static final String CLIENT_LEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    static final String SOUND_EVENT = "net/minecraft/sounds/SoundEvent";
    static final String PLATFORM = "net/bettercombat/Platform";

    static void verifyClass(byte[] bytes, String name) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        new ClassReader(bytes).accept(new CheckClassAdapter(new ClassWriter(0), true), ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed for " + name + "." + mn.name + mn.desc, e);
            }
        }
    }

    static byte[] writeClass(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out, cn.name);
        return out;
    }

    static ClassNode readClass(Path p) throws IOException {
        ClassNode cn = new ClassNode();
        new ClassReader(Files.readAllBytes(p)).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return true;
        }
        return false;
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    static boolean patchPlayerAttackHelper(ClassNode cn) {
        boolean changed = false;

        // 1. Fix inverted null check in evaluateCondition (OFF_HAND_SHIELD)
        MethodNode evalOne = findMethod(
            cn, "evaluateCondition",
            "(L" + COND + ";L" + PLAYER + ";Z)Z"
        );
        for (AbstractInsnNode n = evalOne.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.INVOKEVIRTUAL) {
                MethodInsnNode mi = (MethodInsnNode) n;
                if (mi.owner.equals(PLAYER) && mi.name.equals("getOffhandItem")) {
                    // Expected sequence: ASTORE 3, ALOAD 3, IFNONNULL trueLabel, ALOAD 3, INVOKEVIRTUAL getItem, INSTANCEOF ShieldItem, IFEQ falseLabel, ICONST_1, IRETURN, falseLabel: ICONST_0, IRETURN
                    AbstractInsnNode cur = mi.getNext();
                    while (cur != null && cur.getOpcode() < 0) cur = cur.getNext();
                    if (!(cur instanceof VarInsnNode) || cur.getOpcode() != Opcodes.ASTORE) continue;
                    int slot = ((VarInsnNode) cur).var;
                    AbstractInsnNode load1 = cur.getNext();
                    while (load1 != null && load1.getOpcode() < 0) load1 = load1.getNext();
                    if (!(load1 instanceof VarInsnNode) || load1.getOpcode() != Opcodes.ALOAD || ((VarInsnNode) load1).var != slot) continue;
                    AbstractInsnNode br = load1.getNext();
                    while (br != null && br.getOpcode() < 0) br = br.getNext();
                    if (br instanceof JumpInsnNode && br.getOpcode() == Opcodes.IFNONNULL) {
                        // Find falseLabel by scanning forward for INSTANCEOF ShieldItem -> IFEQ falseLabel
                        LabelNode falseLbl = null;
                        for (AbstractInsnNode s = br.getNext(); s != null; s = s.getNext()) {
                            if (s instanceof TypeInsnNode && s.getOpcode() == Opcodes.INSTANCEOF && ((TypeInsnNode) s).desc.equals(SHIELD_ITEM)) {
                                AbstractInsnNode ifeq = s.getNext();
                                while (ifeq != null && ifeq.getOpcode() < 0) ifeq = ifeq.getNext();
                                if (ifeq instanceof JumpInsnNode && ifeq.getOpcode() == Opcodes.IFEQ) {
                                    falseLbl = ((JumpInsnNode) ifeq).label;
                                    break;
                                }
                            }
                        }
                        if (falseLbl == null) throw new IllegalStateException("Could not find ShieldItem IFEQ target");
                        JumpInsnNode j = (JumpInsnNode) br;
                        j.setOpcode(Opcodes.IFNULL);
                        j.label = falseLbl;
                        changed = true;
                        break;
                    }
                }
            }
        }

        // 2. Replace evaluateConditions stream with zero-alloc loop
        MethodNode evalAll = findMethod(
            cn, "evaluateConditions",
            "([L" + COND + ";L" + PLAYER + ";Z)Z"
        );
        boolean evalAllUsesStream = false;
        for (AbstractInsnNode n = evalAll.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode && ((MethodInsnNode) n).owner.equals("java/util/Arrays") && ((MethodInsnNode) n).name.equals("stream")) {
                evalAllUsesStream = true;
                break;
            }
        }
        if (evalAllUsesStream) {
            InsnList il = new InsnList();
            LabelNode loop = new LabelNode();
            LabelNode retTrue = new LabelNode();
            LabelNode next = new LabelNode();
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(loop);
            il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"[L" + COND + ";", PLAYER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, retTrue));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PAH, "evaluateCondition", "(L" + COND + ";L" + PLAYER + ";Z)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, next));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(next);
            il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"[L" + COND + ";", PLAYER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new IincInsnNode(3, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, loop));
            il.add(retTrue);
            il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"[L" + COND + ";", PLAYER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            evalAll.instructions = il;
            evalAll.tryCatchBlocks.clear();
            evalAll.localVariables = null;
            changed = true;
        }

        // An attack without conditions has null here, like most attacks of swords. The stream of selectAttack skipped
        // it, so the loop must do the same. This also repairs a jar that has the loop without this check.
        AbstractInsnNode first = evalAll.instructions.getFirst();
        while (first != null && first.getOpcode() < 0) first = first.getNext();
        if (first.getOpcode() != Opcodes.ALOAD) {
            LabelNode hasConditions = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new JumpInsnNode(Opcodes.IFNONNULL, hasConditions));
            guard.add(new InsnNode(Opcodes.ICONST_1));
            guard.add(new InsnNode(Opcodes.IRETURN));
            guard.add(hasConditions);
            guard.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"[L" + COND + ";", PLAYER, Opcodes.INTEGER}, 0, new Object[]{}));
            evalAll.instructions.insert(guard);
            changed = true;
        }

        // 3. Add zero-alloc oalgo$filterAttacks helper and call it from selectAttack
        String filterDesc = "([L" + ATTACK + ";L" + PLAYER + ";Z)[L" + ATTACK + ";";
        if (!hasMethod(cn, "oalgo$filterAttacks", filterDesc)) {
            MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$filterAttacks", filterDesc, null, null);
            InsnList il = new InsnList();
            // locals: 0=attacks, 1=player, 2=isDualWielding, 3=matchCount, 4=i, 5=atk, 6=out, 7=w
            LabelNode countLoop = new LabelNode();
            LabelNode countNext = new LabelNode();
            LabelNode countDone = new LabelNode();
            LabelNode checkAll = new LabelNode();
            LabelNode fillLoop = new LabelNode();
            LabelNode fillNext = new LabelNode();
            LabelNode fillDone = new LabelNode();
            Object[] fCount = new Object[]{"[L" + ATTACK + ";", PLAYER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
            Object[] fFill = new Object[]{"[L" + ATTACK + ";", PLAYER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "[L" + ATTACK + ";", Opcodes.INTEGER};

            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(countLoop);
            il.add(new FrameNode(Opcodes.F_NEW, fCount.length, fCount, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, countDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATTACK, "conditions", "()[L" + COND + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PAH, "evaluateConditions", "([L" + COND + ";L" + PLAYER + ";Z)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, countNext));
            il.add(new IincInsnNode(3, 1));
            il.add(countNext);
            il.add(new FrameNode(Opcodes.F_NEW, fCount.length, fCount, 0, new Object[]{}));
            il.add(new IincInsnNode(4, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, countLoop));

            il.add(countDone);
            il.add(new FrameNode(Opcodes.F_NEW, fCount.length, fCount, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, checkAll));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(checkAll);
            il.add(new FrameNode(Opcodes.F_NEW, fCount.length, fCount, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, ATTACK));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(fillLoop);
            Object[] fFillExact = new Object[]{"[L" + ATTACK + ";", PLAYER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "[L" + ATTACK + ";", Opcodes.INTEGER};
            il.add(new FrameNode(Opcodes.F_NEW, fFillExact.length, fFillExact, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, fillDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATTACK, "conditions", "()[L" + COND + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PAH, "evaluateConditions", "([L" + COND + ";L" + PLAYER + ";Z)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, fillNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new IincInsnNode(6, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(fillNext);
            il.add(new FrameNode(Opcodes.F_NEW, fFillExact.length, fFillExact, 0, new Object[]{}));
            il.add(new IincInsnNode(4, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, fillLoop));

            il.add(fillDone);
            il.add(new FrameNode(Opcodes.F_NEW, fFillExact.length, fFillExact, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new InsnNode(Opcodes.ARETURN));
            helper.instructions = il;
            cn.methods.add(helper);

            MethodNode sel = findMethod(
                cn, "selectAttack",
                "(ILnet/bettercombat/api/WeaponAttributes;L" + PLAYER + ";Z)Lnet/bettercombat/logic/PlayerAttackHelper$AttackSelection;"
            );
            AbstractInsnNode start = null, end = null;
            for (AbstractInsnNode n = sel.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode && ((MethodInsnNode) n).owner.equals("java/util/Arrays") && ((MethodInsnNode) n).name.equals("stream")) {
                    start = n;
                } else if (start != null && n instanceof TypeInsnNode && n.getOpcode() == Opcodes.CHECKCAST && ((TypeInsnNode) n).desc.equals("[L" + ATTACK + ";")) {
                    end = n;
                    break;
                }
            }
            if (start == null || end == null) throw new IllegalStateException("Could not find selectAttack stream block");
            // Remove from start (Arrays.stream) through end (CHECKCAST Attack[]), leaving ALOAD 4 before start
            AbstractInsnNode cur = start;
            while (cur != end) {
                AbstractInsnNode nxt = cur.getNext();
                sel.instructions.remove(cur);
                cur = nxt;
            }
            InsnList repl = new InsnList();
            repl.add(new VarInsnNode(Opcodes.ALOAD, 2));
            repl.add(new VarInsnNode(Opcodes.ILOAD, 3));
            repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PAH, "oalgo$filterAttacks", filterDesc, false));
            sel.instructions.insertBefore(end, repl);
            sel.instructions.remove(end);
            changed = true;
        }
        return changed;
    }

    static boolean patchTargetFinder(ClassNode cn) {
        MethodNode mn = findMethod(
            cn, "getInitialTargets",
            "(L" + PLAYER + ";L" + ENTITY + ";D)Ljava/util/List;"
        );
        boolean hasStream = false;
        AbstractInsnNode streamCall = null, checkCast = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode && ((MethodInsnNode) n).owner.equals("java/util/List") && ((MethodInsnNode) n).name.equals("stream")) {
                hasStream = true;
                streamCall = n;
            } else if (streamCall != null && n instanceof TypeInsnNode && n.getOpcode() == Opcodes.CHECKCAST && ((TypeInsnNode) n).desc.equals("java/util/List")) {
                checkCast = n;
                break;
            }
        }
        if (!hasStream) return false;
        if (checkCast == null) throw new IllegalStateException("Could not find getInitialTargets Collectors.toList checkcast");

        // Replace .stream().filter(...).collect(Collectors.toList()) with oalgo$filterTargets(raw, player, cursorTarget)
        String hDesc = "(Ljava/util/List;L" + PLAYER + ";L" + ENTITY + ";)Ljava/util/List;";
        if (!hasMethod(cn, "oalgo$filterTargets", hDesc)) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$filterTargets", hDesc, null, null);
            InsnList il = new InsnList();
            // locals: 0=raw, 1=player, 2=cursorTarget, 3=out, 4=i, 5=n, 6=e
            LabelNode loop = new LabelNode();
            LabelNode next = new LabelNode();
            LabelNode done = new LabelNode();
            Object[] f = new Object[]{"java/util/List", PLAYER, ENTITY, "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER};
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(loop);
            il.add(new FrameNode(Opcodes.F_NEW, f.length, f, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ENTITY));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TF, "lambda$getInitialTargets$1", "(L" + PLAYER + ";L" + ENTITY + ";L" + ENTITY + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, next));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(next);
            il.add(new FrameNode(Opcodes.F_NEW, f.length, f, 0, new Object[]{}));
            il.add(new IincInsnNode(4, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, loop));
            il.add(done);
            il.add(new FrameNode(Opcodes.F_NEW, f.length, f, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new InsnNode(Opcodes.ARETURN));
            h.instructions = il;
            cn.methods.add(h);
        }

        AbstractInsnNode cur = streamCall;
        while (cur != checkCast) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            cur = nxt;
        }
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TF, "oalgo$filterTargets", hDesc, false));
        mn.instructions.insertBefore(checkCast, repl);
        mn.instructions.remove(checkCast);
        return true;
    }

    static boolean patchFilterClass(ClassNode cn) {
        MethodNode mn = findMethod(cn, "filter", "(Ljava/util/List;)Ljava/util/List;");
        boolean hasStream = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode && ((MethodInsnNode) n).owner.equals("java/util/List") && ((MethodInsnNode) n).name.equals("stream")) {
                hasStream = true;
                break;
            }
        }
        if (!hasStream) return false;

        InsnList il = new InsnList();
        // locals: 0=this, 1=list, 2=out, 3=i, 4=n, 5=e
        LabelNode loop = new LabelNode();
        LabelNode next = new LabelNode();
        LabelNode done = new LabelNode();
        Object[] f = new Object[]{cn.name, "java/util/List", "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER};
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(loop);
        il.add(new FrameNode(Opcodes.F_NEW, f.length, f, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ENTITY));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "lambda$filter$0", "(L" + ENTITY + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, next));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(next);
        il.add(new FrameNode(Opcodes.F_NEW, f.length, f, 0, new Object[]{}));
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loop));
        il.add(done);
        il.add(new FrameNode(Opcodes.F_NEW, f.length, f, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        mn.instructions = il;
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        return true;
    }

    static boolean patchClientNetwork(ClassNode cn) {
        boolean changed = false;

        // Cache Platform.isModLoaded("replaymod")
        if (!hasField(cn, "oalgo$replayModLoaded")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$replayModLoaded", "Ljava/lang/Boolean;", null, null));
            changed = true;
        }
        if (!hasMethod(cn, "oalgo$isReplayModLoaded", "()Z")) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$isReplayModLoaded", "()Z", null, null);
            InsnList il = new InsnList();
            LabelNode cached = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CN, "oalgo$replayModLoaded", "Ljava/lang/Boolean;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, cached));
            il.add(new LdcInsnNode("replaymod"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PLATFORM, "isModLoaded", "(Ljava/lang/String;)Z", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, CN, "oalgo$replayModLoaded", "Ljava/lang/Boolean;"));
            il.add(cached);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/lang/Boolean"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
            il.add(new InsnNode(Opcodes.IRETURN));
            h.instructions = il;
            cn.methods.add(h);
            changed = true;
        }

        // Guard mc.level == null and replace uncached isModLoaded("replaymod") in lambda$handleAttackAnimation$0
        MethodNode anim = findMethod(
            cn, "lambda$handleAttackAnimation$0",
            "(L" + MC + ";Lnet/bettercombat/network/Packets$AttackAnimation;)V"
        );
        AbstractInsnNode first = anim.instructions.getFirst();
        while (first != null && first.getOpcode() < 0) first = first.getNext();
        if (first != null && !(first instanceof FieldInsnNode && ((FieldInsnNode) first).name.equals("level") && first.getNext().getOpcode() == Opcodes.IFNONNULL)) {
            if (!(first instanceof VarInsnNode && first.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) first).var == 0 && first.getNext() instanceof FieldInsnNode && ((FieldInsnNode) first.getNext()).name.equals("level") && first.getNext().getNext() instanceof JumpInsnNode && first.getNext().getNext().getOpcode() == Opcodes.IFNONNULL)) {
                LabelNode ok = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                guard.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", "L" + CLIENT_LEVEL + ";"));
                guard.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                guard.add(new InsnNode(Opcodes.RETURN));
                guard.add(ok);
                guard.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{MC, "net/bettercombat/network/Packets$AttackAnimation"}, 0, new Object[]{}));
                anim.instructions.insert(guard);
                changed = true;
            }
        }
        for (AbstractInsnNode n = anim.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode && "replaymod".equals(((LdcInsnNode) n).cst)) {
                AbstractInsnNode nxt = n.getNext();
                while (nxt != null && nxt.getOpcode() < 0) nxt = nxt.getNext();
                if (nxt instanceof MethodInsnNode && ((MethodInsnNode) nxt).owner.equals(PLATFORM) && ((MethodInsnNode) nxt).name.equals("isModLoaded")) {
                    anim.instructions.insertBefore(n, new MethodInsnNode(Opcodes.INVOKESTATIC, CN, "oalgo$isReplayModLoaded", "()Z", false));
                    anim.instructions.remove(n);
                    anim.instructions.remove(nxt);
                    changed = true;
                    break;
                }
            }
        }

        // Guard mc.level == null and soundEvent == null in lambda$handleAttackSound$0
        MethodNode snd = findMethod(
            cn, "lambda$handleAttackSound$0",
            "(Lnet/bettercombat/network/Packets$AttackSound;L" + MC + ";)V"
        );
        boolean sndGuarded = false;
        for (AbstractInsnNode n = snd.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode && n.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) n).var == 1) {
                AbstractInsnNode n1 = n.getNext();
                if (n1 instanceof FieldInsnNode && ((FieldInsnNode) n1).name.equals("level") && n1.getNext() instanceof JumpInsnNode && n1.getNext().getOpcode() == Opcodes.IFNONNULL) {
                    sndGuarded = true;
                    break;
                }
            }
        }
        if (!sndGuarded) {
            LabelNode lvlOk = new LabelNode();
            InsnList lvlGuard = new InsnList();
            lvlGuard.add(new VarInsnNode(Opcodes.ALOAD, 1));
            lvlGuard.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", "L" + CLIENT_LEVEL + ";"));
            lvlGuard.add(new JumpInsnNode(Opcodes.IFNONNULL, lvlOk));
            lvlGuard.add(new InsnNode(Opcodes.RETURN));
            lvlGuard.add(lvlOk);
            lvlGuard.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"net/bettercombat/network/Packets$AttackSound", MC}, 0, new Object[]{}));
            snd.instructions.insert(lvlGuard);

            // Guard soundEvent == null right after CHECKCAST SoundEvent -> ASTORE 2
            for (AbstractInsnNode n = snd.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof TypeInsnNode && n.getOpcode() == Opcodes.CHECKCAST && ((TypeInsnNode) n).desc.equals(SOUND_EVENT)) {
                    AbstractInsnNode st = n.getNext();
                    while (st != null && st.getOpcode() < 0) st = st.getNext();
                    if (st instanceof VarInsnNode && st.getOpcode() == Opcodes.ASTORE && ((VarInsnNode) st).var == 2) {
                        LabelNode sndOk = new LabelNode();
                        InsnList sndGuard = new InsnList();
                        sndGuard.add(new VarInsnNode(Opcodes.ALOAD, 2));
                        sndGuard.add(new JumpInsnNode(Opcodes.IFNONNULL, sndOk));
                        sndGuard.add(new InsnNode(Opcodes.RETURN));
                        sndGuard.add(sndOk);
                        sndGuard.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"net/bettercombat/network/Packets$AttackSound", MC, SOUND_EVENT}, 0, new Object[]{}));
                        snd.instructions.insert(st, sndGuard);
                        break;
                    }
                }
            }
            changed = true;
        }
        return changed;
    }

    static boolean patchSoundHelper(ClassNode cn) {
        MethodNode mn = findMethod(
            cn, "playSound",
            "(Lnet/minecraft/server/level/ServerLevel;L" + ENTITY + ";Lnet/bettercombat/api/WeaponAttributes$Sound;)V"
        );
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode && n.getOpcode() == Opcodes.CHECKCAST && ((TypeInsnNode) n).desc.equals(SOUND_EVENT)) {
                AbstractInsnNode st = n.getNext();
                while (st != null && st.getOpcode() < 0) st = st.getNext();
                if (st instanceof VarInsnNode && st.getOpcode() == Opcodes.ASTORE && ((VarInsnNode) st).var == 5) {
                    AbstractInsnNode next = st.getNext();
                    while (next != null && next.getOpcode() < 0) next = next.getNext();
                    if (next instanceof VarInsnNode && next.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) next).var == 5
                        && next.getNext() instanceof JumpInsnNode && next.getNext().getOpcode() == Opcodes.IFNONNULL) {
                        return false;
                    }
                    LabelNode ok = new LabelNode();
                    InsnList guard = new InsnList();
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 5));
                    guard.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                    guard.add(new InsnNode(Opcodes.RETURN));
                    guard.add(ok);
                    guard.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
                        "net/minecraft/server/level/ServerLevel",
                        ENTITY,
                        "net/bettercombat/api/WeaponAttributes$Sound",
                        Opcodes.FLOAT,
                        "net/bettercombat/network/Packets$AttackSound",
                        SOUND_EVENT
                    }, 0, new Object[]{}));
                    mn.instructions.insert(st, guard);
                    return true;
                }
            }
        }
        throw new IllegalStateException("Could not find SoundEvent ASTORE 5 in SoundHelper.playSound");
    }

    public static void main(String[] args) throws Exception {
        boolean apply = args[0].equals("--apply");
        Path dir = Paths.get(args[1]);
        boolean anyChanged = false;
        String[] files = {
            "net/bettercombat/logic/PlayerAttackHelper.class",
            "net/bettercombat/client/collision/TargetFinder.class",
            "net/bettercombat/client/collision/TargetFinder$CollisionFilter.class",
            "net/bettercombat/client/collision/TargetFinder$RadialFilter.class",
            "net/bettercombat/client/ClientNetwork.class",
            "net/bettercombat/utils/SoundHelper.class"
        };
        for (String rel : files) {
            Path p = dir.resolve(rel);
            ClassNode cn = readClass(p);
            boolean ch;
            switch (rel) {
                case "net/bettercombat/logic/PlayerAttackHelper.class": ch = patchPlayerAttackHelper(cn); break;
                case "net/bettercombat/client/collision/TargetFinder.class": ch = patchTargetFinder(cn); break;
                case "net/bettercombat/client/collision/TargetFinder$CollisionFilter.class":
                case "net/bettercombat/client/collision/TargetFinder$RadialFilter.class": ch = patchFilterClass(cn); break;
                case "net/bettercombat/client/ClientNetwork.class": ch = patchClientNetwork(cn); break;
                case "net/bettercombat/utils/SoundHelper.class": ch = patchSoundHelper(cn); break;
                default: throw new IllegalStateException("Unknown: " + rel);
            }
            if (ch) {
                anyChanged = true;
                byte[] out = writeClass(cn);
                if (apply) Files.write(p, out);
            }
        }
        System.out.println(anyChanged ? "CHANGED" : "CLEAN");
        if (!apply && anyChanged) System.exit(1);
    }
}
"""


def _run_asm(jar_path: Path, apply: bool) -> bool:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="oalgo_bc_rework_") as td:
        tdir = Path(td)
        src = tdir / "PatchBetterCombatRework.java"
        src.write_text(JAVA_HELPER, encoding="utf-8")
        subprocess.run([javac, "-cp", asm_cp, str(src)], check=True)
        classes_dir = tdir / "cls"
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for rel in TARGETS:
                if rel not in names:
                    raise RuntimeError(f"Missing {rel} in {jar_path}")
                out = classes_dir / rel
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(zf.read(rel))
        cp = f"{tdir};{asm_cp}" if sys.platform == "win32" else f"{tdir}:{asm_cp}"
        mode = "--apply" if apply else "--check"
        proc = subprocess.run([java, "-cp", cp, "PatchBetterCombatRework", mode, str(classes_dir)], capture_output=True, text=True)
        if apply:
            if proc.returncode != 0:
                raise RuntimeError(f"ASM helper apply failed (rc={proc.returncode}):\n{proc.stdout}\n{proc.stderr}")
        elif proc.returncode not in (0, 1) or proc.stdout.strip() not in ("CLEAN", "CHANGED"):
            raise RuntimeError(f"ASM helper check failed (rc={proc.returncode}):\n{proc.stdout}\n{proc.stderr}")
        changed = proc.stdout.strip() == "CHANGED"
        if apply and changed:
            repl = {rel: (classes_dir / rel).read_bytes() for rel in TARGETS}
            rewrite_jar_atomic(jar_path, repl)
            verify_zip_integrity(jar_path)
        return changed


def self_test(jar_path: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="oalgo_bc_st_") as td:
        tdir = Path(td)
        a = tdir / "a.jar"
        b = tdir / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        _run_asm(a, True)
        h1 = sha256_file(a)
        _run_asm(a, True)
        h2 = sha256_file(a)
        _run_asm(b, True)
        h3 = sha256_file(b)
        idem = h1 == h2
        det = h1 == h3
        neg = not _run_asm(a, False)
        with zipfile.ZipFile(a, "r") as zf:
            tz = zf.testzip()
            bad_jij = 0
            for n in zf.namelist():
                if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                    zi = zf.getinfo(n)
                    if zi.compress_type != zipfile.ZIP_STORED:
                        bad_jij += 1
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip={tz} bad_jij={bad_jij}")
        if not (idem and det and neg and tz is None and bad_jij == 0):
            raise SystemExit(2)


def main() -> int:
    ap = argparse.ArgumentParser()
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("target", nargs="?", default=str(DEFAULT_JAR))
    args = ap.parse_args()
    jar = Path(args.target)
    if args.self_test:
        self_test(jar)
        return 0
    changed = _run_asm(jar, apply=args.apply)
    if args.check:
        print("PENDING" if changed else "PATCHED")
        return 1 if changed else 0
    print(f"{'APPLIED' if changed else 'UP_TO_DATE'} {jar.name} SHA256={sha256_file(jar)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
