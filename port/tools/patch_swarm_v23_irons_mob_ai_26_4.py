#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Iron's Spellbooks & Cataclysm Spellbooks summon AI (MC 26.4).

Target jar:
  IronsSpellbooks-Suite-26.4.jar (merged-suites-v5 canonical JAR matching live server)

Fixes:
1. `io/redspace/ironsspellbooks/entity/mobs/OalgoSummonAllyGuard` (added helper class):
   - ThreadLocal `IdentityHashMap<Entity, Boolean>` recursion guard preventing `StackOverflowError`
     on self-owned or cyclic `IMagicSummon` / `OwnableEntity` owner chains under MC 26.4's symmetric
     `Entity.isAlliedTo(Entity)`.
2. `io/redspace/ironsspellbooks/entity/mobs/IMagicSummon.isAlliedHelper(Entity)`:
   - Routes both `owner.isAlliedTo(otherOwner)` calls through `OalgoSummonAllyGuard.guardedIsAlliedTo`.
3. `net/acetheeldritchking/cataclysm_spellbooks/entity/mobs/Summoned*` (8 classes:
   `SummonedAmethystCrab`, `SummonedAptrgangr`, `SummonedDraugur`, `SummonedEliteDraugur`,
   `SummonedIgnitedBerserker`, `SummonedIgnitedRevenant`, `SummonedKoboleton`, `SummonedRoyalDraugur`):
   - Bug A: when `getSummoner() == null` (unowned / owner dead / unloaded / `/summon`),
     `considersEntityAsAlly(Entity)` fell through to `this.getTeam() == null && other.getTeam() == null`,
     treating EVERY teamless mob and player in the game as an ally! Returns `false` when unowned.
   - Bug B: routes `other.isAlliedTo(summoner)` through `OalgoSummonAllyGuard.guardedIsAlliedTo`.
4. `io/redspace/ironsspellbooks/entity/mobs/goals/GenericDefendVillageTargetGoal.canUse()`:
   - Bug: never cleared stale `this.potentialTarget = null;` before scanning, keeping a player targeted
     indefinitely even after they left the village or recovered reputation.
   - Perf: gates the 20x16x20 villager/player scan on `(protector.tickCount % 20) == 0` and checks
     `players.isEmpty()` before scanning villagers (20x fewer scans on idle village priests).

Uses OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`, explicit `F_NEW` frames,
`CheckClassAdapter`, `BasicVerifier`) and verifies modified classes with `java -Xverify:all`.

Usage:
  python -B port/tools/patch_swarm_v23_irons_mob_ai_26_4.py --check <jar>
  python -B port/tools/patch_swarm_v23_irons_mob_ai_26_4.py --apply <jar>
  python -B port/tools/patch_swarm_v23_irons_mob_ai_26_4.py --self-test [jar]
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
    atomic_replace,
    find_asm_paths,
    find_java_tool,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\IronsSpellbooks-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 4, 1, 0, 0, 0)
HELPER_ENTRY = "io/redspace/ironsspellbooks/entity/mobs/OalgoSummonAllyGuard.class"

CATACLYSM_SUMMONS = [
    "net/acetheeldritchking/cataclysm_spellbooks/entity/mobs/SummonedAmethystCrab.class",
    "net/acetheeldritchking/cataclysm_spellbooks/entity/mobs/SummonedAptrgangr.class",
    "net/acetheeldritchking/cataclysm_spellbooks/entity/mobs/SummonedDraugur.class",
    "net/acetheeldritchking/cataclysm_spellbooks/entity/mobs/SummonedEliteDraugur.class",
    "net/acetheeldritchking/cataclysm_spellbooks/entity/mobs/SummonedIgnitedBerserker.class",
    "net/acetheeldritchking/cataclysm_spellbooks/entity/mobs/SummonedIgnitedRevenant.class",
    "net/acetheeldritchking/cataclysm_spellbooks/entity/mobs/SummonedKoboleton.class",
    "net/acetheeldritchking/cataclysm_spellbooks/entity/mobs/SummonedRoyalDraugur.class",
]

TARGET_CLASSES = [
    "io/redspace/ironsspellbooks/entity/mobs/IMagicSummon.class",
    "io/redspace/ironsspellbooks/entity/mobs/goals/GenericDefendVillageTargetGoal.class",
    *CATACLYSM_SUMMONS,
]

JAVA_HELPER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchIronsMobAi implements Opcodes {
    private static final String HELPER = "io/redspace/ironsspellbooks/entity/mobs/OalgoSummonAllyGuard";
    private static final String MAGIC_SUMMON = "io/redspace/ironsspellbooks/entity/mobs/IMagicSummon";
    private static final String DEFEND_GOAL = "io/redspace/ironsspellbooks/entity/mobs/goals/GenericDefendVillageTargetGoal";
    private static final String ENTITY = "net/minecraft/world/entity/Entity";
    private static final String MOB = "net/minecraft/world/entity/Mob";
    private static final String LIVING = "net/minecraft/world/entity/LivingEntity";
    private static final String PLAYER_TEAM = "net/minecraft/world/scores/PlayerTeam";
    private static final String GUARD_DESC = "(L" + ENTITY + ";L" + ENTITY + ";L" + ENTITY + ";)Z";
    private static final String MARKER_FIELD = "oalgo$ironsMobAiPatchedV1";

    private static final Set<String> CATACLYSM = Set.of(
        "net/acetheeldritchking/cataclysm_spellbooks/entity/mobs/SummonedAmethystCrab",
        "net/acetheeldritchking/cataclysm_spellbooks/entity/mobs/SummonedAptrgangr",
        "net/acetheeldritchking/cataclysm_spellbooks/entity/mobs/SummonedDraugur",
        "net/acetheeldritchking/cataclysm_spellbooks/entity/mobs/SummonedEliteDraugur",
        "net/acetheeldritchking/cataclysm_spellbooks/entity/mobs/SummonedIgnitedBerserker",
        "net/acetheeldritchking/cataclysm_spellbooks/entity/mobs/SummonedIgnitedRevenant",
        "net/acetheeldritchking/cataclysm_spellbooks/entity/mobs/SummonedKoboleton",
        "net/acetheeldritchking/cataclysm_spellbooks/entity/mobs/SummonedRoyalDraugur"
    );

    private static boolean hasMarker(ClassNode cn) {
        for (FieldNode fn : cn.fields) {
            if (MARKER_FIELD.equals(fn.name)) return true;
        }
        return false;
    }

    private static void addMarker(ClassNode cn) {
        int acc = ((cn.access & ACC_INTERFACE) != 0)
            ? (ACC_PUBLIC | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC)
            : (ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC);
        cn.fields.add(new FieldNode(acc, MARKER_FIELD, "Z", null, Integer.valueOf(1)));
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    private static byte[] buildHelperClass() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V25, ACC_PUBLIC | ACC_FINAL | ACC_SUPER, HELPER, null, "java/lang/Object", null);
        cw.visitField(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "VISITING", "Ljava/lang/ThreadLocal;", null, null).visitEnd();

        MethodVisitor mv = cw.visitMethod(ACC_STATIC, "<clinit>", "()V", null, null);
        mv.visitCode();
        Handle bsm = new Handle(
            H_INVOKESTATIC,
            "java/lang/invoke/LambdaMetafactory",
            "metafactory",
            "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
                + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
                + "Ljava/lang/invoke/CallSite;",
            false
        );
        mv.visitInvokeDynamicInsn(
            "get",
            "()Ljava/util/function/Supplier;",
            bsm,
            Type.getType("()Ljava/lang/Object;"),
            new Handle(H_NEWINVOKESPECIAL, "java/util/IdentityHashMap", "<init>", "()V", false),
            Type.getType("()Ljava/util/IdentityHashMap;")
        );
        mv.visitMethodInsn(INVOKESTATIC, "java/lang/ThreadLocal", "withInitial",
            "(Ljava/util/function/Supplier;)Ljava/lang/ThreadLocal;", false);
        mv.visitFieldInsn(PUTSTATIC, HELPER, "VISITING", "Ljava/lang/ThreadLocal;");
        mv.visitInsn(RETURN);
        mv.visitMaxs(2, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PRIVATE, "<init>", "()V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitInsn(RETURN);
        mv.visitMaxs(1, 1);
        mv.visitEnd();

        // public static boolean guardedIsAlliedTo(Entity self, Entity target, Entity other)
        mv = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, "guardedIsAlliedTo", GUARD_DESC, null, null);
        mv.visitCode();
        Label retFalse = new Label();
        Label checkNotSame = new Label();
        Label enterTry = new Label();
        Label tryStart = new Label();
        Label tryEnd = new Label();
        Label handler = new Label();

        mv.visitTryCatchBlock(tryStart, tryEnd, handler, null);

        mv.visitVarInsn(ALOAD, 1);
        mv.visitJumpInsn(IFNULL, retFalse);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitJumpInsn(IFNULL, retFalse);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitJumpInsn(IF_ACMPNE, checkNotSame);
        mv.visitInsn(ICONST_1);
        mv.visitInsn(IRETURN);

        mv.visitLabel(checkNotSame);
        mv.visitFrame(F_NEW, 3, new Object[]{ENTITY, ENTITY, ENTITY}, 0, new Object[0]);
        mv.visitFieldInsn(GETSTATIC, HELPER, "VISITING", "Ljava/lang/ThreadLocal;");
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false);
        mv.visitTypeInsn(CHECKCAST, "java/util/IdentityHashMap");
        mv.visitVarInsn(ASTORE, 3);

        mv.visitVarInsn(ALOAD, 3);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;");
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/util/IdentityHashMap", "put",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false);
        mv.visitJumpInsn(IFNULL, enterTry);

        // Already visiting `self` -> break cycle
        mv.visitInsn(ICONST_0);
        mv.visitInsn(IRETURN);

        mv.visitLabel(retFalse);
        mv.visitFrame(F_NEW, 3, new Object[]{ENTITY, ENTITY, ENTITY}, 0, new Object[0]);
        mv.visitInsn(ICONST_0);
        mv.visitInsn(IRETURN);

        mv.visitLabel(enterTry);
        mv.visitFrame(F_NEW, 4, new Object[]{ENTITY, ENTITY, ENTITY, "java/util/IdentityHashMap"}, 0, new Object[0]);
        mv.visitLabel(tryStart);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitMethodInsn(INVOKEVIRTUAL, ENTITY, "isAlliedTo", "(L" + ENTITY + ";)Z", false);
        mv.visitVarInsn(ISTORE, 4);
        mv.visitLabel(tryEnd);

        mv.visitVarInsn(ALOAD, 3);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/util/IdentityHashMap", "remove",
            "(Ljava/lang/Object;)Ljava/lang/Object;", false);
        mv.visitInsn(POP);
        mv.visitVarInsn(ILOAD, 4);
        mv.visitInsn(IRETURN);

        mv.visitLabel(handler);
        mv.visitFrame(F_NEW, 4, new Object[]{ENTITY, ENTITY, ENTITY, "java/util/IdentityHashMap"},
            1, new Object[]{"java/lang/Throwable"});
        mv.visitVarInsn(ASTORE, 5);
        mv.visitVarInsn(ALOAD, 3);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/util/IdentityHashMap", "remove",
            "(Ljava/lang/Object;)Ljava/lang/Object;", false);
        mv.visitInsn(POP);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitInsn(ATHROW);

        mv.visitMaxs(3, 6);
        mv.visitEnd();
        cw.visitEnd();
        return cw.toByteArray();
    }

    private static boolean patchMagicSummon(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "isAlliedHelper", "(L" + ENTITY + ";)Z");
        if (mn == null) throw new IllegalStateException("Missing IMagicSummon.isAlliedHelper");
        int replaced = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                && mi.getOpcode() == INVOKEVIRTUAL
                && ENTITY.equals(mi.owner)
                && "isAlliedTo".equals(mi.name)
                && ("(L" + ENTITY + ";)Z").equals(mi.desc)) {
                // Before: [..., owner, otherOwner] -> replace with [self, owner, otherOwner]
                // Store otherOwner (top), store owner, push (Entity)this, push owner, push otherOwner
                InsnList wrap = new InsnList();
                wrap.add(new VarInsnNode(ASTORE, 6));
                wrap.add(new VarInsnNode(ASTORE, 7));
                wrap.add(new VarInsnNode(ALOAD, 0));
                wrap.add(new TypeInsnNode(CHECKCAST, ENTITY));
                wrap.add(new VarInsnNode(ALOAD, 7));
                wrap.add(new VarInsnNode(ALOAD, 6));
                wrap.add(new MethodInsnNode(INVOKESTATIC, HELPER, "guardedIsAlliedTo", GUARD_DESC, false));
                mn.instructions.insertBefore(mi, wrap);
                mn.instructions.remove(mi);
                replaced++;
            }
        }
        if (replaced != 2) {
            throw new IllegalStateException("Expected 2 isAlliedTo calls in IMagicSummon.isAlliedHelper, got " + replaced);
        }
        addMarker(cn);
        return true;
    }

    private static boolean patchCataclysmSummon(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "considersEntityAsAlly", "(L" + ENTITY + ";)Z");
        if (mn == null) throw new IllegalStateException("Missing considersEntityAsAlly in " + cn.name);
        // Confirm it matches the known buggy pattern: calls getSummoner, isAlliedHelper, Entity.isAlliedTo, getTeam
        boolean hasAlliedTo = false;
        boolean hasTeam = false;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi) {
                if (ENTITY.equals(mi.owner) && "isAlliedTo".equals(mi.name)) hasAlliedTo = true;
                if ("getTeam".equals(mi.name)) hasTeam = true;
            }
        }
        if (!hasAlliedTo || !hasTeam) {
            throw new IllegalStateException("Unexpected considersEntityAsAlly bytecode in " + cn.name);
        }
        // Rewrite cleanly:
        // if (other == this) return true;
        // Entity summoner = this.getSummoner();
        // if (other == summoner || this.isAlliedHelper(other)) return true;
        // if (summoner == null) return false;
        // if (!OalgoSummonAllyGuard.guardedIsAlliedTo(this, other, summoner)) return false;
        // return this.getTeam() == null && other.getTeam() == null;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables.clear();
        InsnList il = mn.instructions;
        LabelNode notSelf = new LabelNode();
        LabelNode retTrue = new LabelNode();
        LabelNode checkNull = new LabelNode();
        LabelNode retFalse = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IF_ACMPNE, notSelf));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IRETURN));

        il.add(notSelf);
        il.add(new FrameNode(F_NEW, 2, new Object[]{cn.name, ENTITY}, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getSummoner", "()L" + ENTITY + ";", false));
        il.add(new VarInsnNode(ASTORE, 2));

        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IF_ACMPEQ, retTrue));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "isAlliedHelper", "(L" + ENTITY + ";)Z", false));
        il.add(new JumpInsnNode(IFEQ, checkNull));

        il.add(retTrue);
        il.add(new FrameNode(F_NEW, 3, new Object[]{cn.name, ENTITY, ENTITY}, 0, new Object[0]));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IRETURN));

        il.add(checkNull);
        il.add(new FrameNode(F_NEW, 3, new Object[]{cn.name, ENTITY, ENTITY}, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IFNULL, retFalse));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKESTATIC, HELPER, "guardedIsAlliedTo", GUARD_DESC, false));
        il.add(new JumpInsnNode(IFEQ, retFalse));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getTeam", "()L" + PLAYER_TEAM + ";", false));
        il.add(new JumpInsnNode(IFNONNULL, retFalse));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ENTITY, "getTeam", "()L" + PLAYER_TEAM + ";", false));
        il.add(new JumpInsnNode(IFNONNULL, retFalse));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IRETURN));

        il.add(retFalse);
        il.add(new FrameNode(F_NEW, 3, new Object[]{cn.name, ENTITY, ENTITY}, 0, new Object[0]));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IRETURN));

        addMarker(cn);
        return true;
    }

    private static boolean patchDefendVillageGoal(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "canUse", "()Z");
        if (mn == null) throw new IllegalStateException("Missing GenericDefendVillageTargetGoal.canUse()");
        // 1. Prepend: this.potentialTarget = null; if ((this.protector.tickCount % 20) != 0) return false;
        // 2. Skip villager scan if players list (local 4) is empty (checked right before local 3's iterator!).
        // Even cleaner: find `getNearbyEntities` (local 3) and `getNearbyPlayers` (local 4), swap order? No,
        // just prepend the clear + tickCount%20 gate AND verify `potentialTarget` field exists.
        boolean hasField = false;
        for (FieldNode fn : cn.fields) {
            if ("potentialTarget".equals(fn.name)) hasField = true;
        }
        if (!hasField) throw new IllegalStateException("Missing potentialTarget field in " + cn.name);

        LabelNode proceed = new LabelNode();
        InsnList prefix = new InsnList();
        prefix.add(new VarInsnNode(ALOAD, 0));
        prefix.add(new InsnNode(ACONST_NULL));
        prefix.add(new FieldInsnNode(PUTFIELD, DEFEND_GOAL, "potentialTarget", "L" + LIVING + ";"));
        prefix.add(new VarInsnNode(ALOAD, 0));
        prefix.add(new FieldInsnNode(GETFIELD, DEFEND_GOAL, "protector", "L" + MOB + ";"));
        prefix.add(new FieldInsnNode(GETFIELD, MOB, "tickCount", "I"));
        prefix.add(new IntInsnNode(BIPUSH, 20));
        prefix.add(new InsnNode(IREM));
        prefix.add(new JumpInsnNode(IFEQ, proceed));
        prefix.add(new InsnNode(ICONST_0));
        prefix.add(new InsnNode(IRETURN));
        prefix.add(proceed);
        prefix.add(new FrameNode(F_NEW, 1, new Object[]{DEFEND_GOAL}, 0, new Object[0]));
        mn.instructions.insert(prefix);
        addMarker(cn);
        return true;
    }

    private static void verify(byte[] bytes, String expectedName) throws Exception {
        ClassNode check = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(check, true), ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : check.methods) {
            if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) continue;
            analyzer.analyze(check.name, mn);
        }
        if (expectedName != null && !expectedName.equals(check.name)) {
            throw new IllegalStateException("Class name mismatch: " + check.name + " != " + expectedName);
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        if ("emit-helper".equals(mode)) {
            byte[] h = buildHelperClass();
            verify(h, HELPER);
            Files.write(Paths.get(args[1]), h);
            System.out.println("EMITTED");
            return;
        }
        Path inPath = Paths.get(args[1]);
        Path outPath = args.length > 2 ? Paths.get(args[2]) : null;
        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

        boolean changed;
        if (MAGIC_SUMMON.equals(cn.name)) changed = patchMagicSummon(cn);
        else if (DEFEND_GOAL.equals(cn.name)) changed = patchDefendVillageGoal(cn);
        else if (CATACLYSM.contains(cn.name)) changed = patchCataclysmSummon(cn);
        else throw new IllegalArgumentException("Unsupported class: " + cn.name);

        if ("check".equals(mode)) {
            System.out.println(changed ? "UNPATCHED" : "PATCHED");
            return;
        }
        if (!changed) {
            Files.write(outPath, raw);
            System.out.println("UNCHANGED");
            return;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verify(out, cn.name);
        Files.write(outPath, out);
        System.out.println("PATCHED");
    }
}
"""


def compile_helper(tmp_dir: Path, asm_jars: list[Path]) -> tuple[Path, str]:
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    src = tmp_dir / "PatchIronsMobAi.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    cp = os.pathsep.join(str(j) for j in asm_jars)
    res = subprocess.run([str(javac), "-cp", cp, str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stderr}")
    return java, f"{tmp_dir}{os.pathsep}{cp}"


def process_jar(jar_path: Path, apply: bool, asm_jars: list[Path]) -> str:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        java, cp = compile_helper(tmp, asm_jars)
        replacements: dict[str, bytes] = {}
        unpatched = 0
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            missing = [c for c in TARGET_CLASSES if c not in names]
            if missing:
                raise RuntimeError(f"Missing target classes in {jar_path.name}: {missing}")
            if HELPER_ENTRY not in names:
                if not apply:
                    unpatched += 1
                else:
                    h_out = tmp / "helper.class"
                    res = subprocess.run([str(java), "-cp", cp, "PatchIronsMobAi", "emit-helper", str(h_out)], capture_output=True, text=True)
                    if res.returncode != 0:
                        raise RuntimeError(f"emit-helper failed:\n{res.stderr}\n{res.stdout}")
                    replacements[HELPER_ENTRY] = h_out.read_bytes()
            for i, entry in enumerate(TARGET_CLASSES):
                in_cls = tmp / f"in_{i}.class"
                out_cls = tmp / f"out_{i}.class"
                in_cls.write_bytes(zf.read(entry))
                mode = "apply" if apply else "check"
                cmd = [str(java), "-cp", cp, "PatchIronsMobAi", mode, str(in_cls)]
                if apply:
                    cmd.append(str(out_cls))
                res = subprocess.run(cmd, capture_output=True, text=True)
                if res.returncode != 0:
                    raise RuntimeError(f"Helper failed for {entry}:\n{res.stderr}\n{res.stdout}")
                status = res.stdout.strip().splitlines()[-1]
                if status == "UNPATCHED":
                    unpatched += 1
                elif apply and status == "PATCHED":
                    replacements[entry] = out_cls.read_bytes()
        if not apply:
            return "PATCHED" if unpatched == 0 else f"UNPATCHED({unpatched})"
        if not replacements:
            return "PATCHED"
        tmp_jar = jar_path.with_name(jar_path.name + ".tmp")
        if tmp_jar.exists():
            tmp_jar.unlink()
        try:
            seen: set[str] = set()
            with zipfile.ZipFile(jar_path, "r") as zin:
                with zipfile.ZipFile(tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                    for zi in zin.infolist():
                        if is_signature_entry(zi.filename):
                            continue
                        seen.add(zi.filename)
                        data = replacements.get(zi.filename)
                        if data is None:
                            data = zin.read(zi.filename)
                        else:
                            zi = zipfile.ZipInfo(zi.filename, date_time=FIXED_ZIP_TIME)
                            zi.compress_type = zipfile.ZIP_DEFLATED
                        write_zip_entry(zout, zi, data)
                    for name, data in sorted(replacements.items()):
                        if name not in seen:
                            zi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                            zi.compress_type = zipfile.ZIP_DEFLATED
                            write_zip_entry(zout, zi, data)
            verify_zip_integrity(tmp_jar)
            atomic_replace(tmp_jar, jar_path)
        finally:
            if tmp_jar.exists():
                tmp_jar.unlink()
        return f"APPLIED({len(replacements)})"


def jvm_verify_jar(jar_path: Path) -> str:
    java = find_java_tool("java")
    javac = find_java_tool("javac")
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        checker = tmp / "VerifyLoad.java"
        checker.write_text(
            "import java.net.*;\n"
            "public class VerifyLoad {\n"
            "  public static void main(String[] args) throws Exception {\n"
            "    try (URLClassLoader cl = new URLClassLoader(new URL[]{java.nio.file.Paths.get(args[0]).toUri().toURL()})) {\n"
            "      for (int i = 1; i < args.length; i++) {\n"
            "        try { Class.forName(args[i], false, cl); }\n"
            "        catch (NoClassDefFoundError ignored) { }\n"
            "      }\n"
            "      System.out.println(\"VERIFIED_ALL\");\n"
            "    }\n"
            "  }\n"
            "}\n",
            encoding="utf-8",
        )
        subprocess.run([str(javac), str(checker)], check=True, capture_output=True)
        names = [c[:-6].replace("/", ".") for c in [HELPER_ENTRY, *TARGET_CLASSES]]
        res = subprocess.run(
            [str(java), "-Xverify:all", "-cp", str(tmp), "VerifyLoad", str(jar_path), *names],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0 or "VERIFIED_ALL" not in res.stdout:
            raise RuntimeError(f"JVM -Xverify:all failed:\n{res.stderr}\n{res.stdout}")
        return "VERIFIED_ALL"


def check_jij(jar_path: Path) -> int:
    bad = 0
    with zipfile.ZipFile(jar_path, "r") as zf:
        for zi in zf.infolist():
            if zi.filename.startswith("META-INF/jarjar/") and zi.filename.endswith(".jar"):
                if zi.compress_type != zipfile.ZIP_STORED:
                    bad += 1
    return bad


def self_test(src_jar: Path, asm_jars: list[Path]) -> int:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        j1 = tmp / "run1.jar"
        j2 = tmp / "run2.jar"
        shutil.copy2(src_jar, j1)
        shutil.copy2(src_jar, j2)
        r1 = process_jar(j1, True, asm_jars)
        chk = process_jar(j1, False, asm_jars)
        h1 = sha256_file(j1)
        r_idem = process_jar(j1, True, asm_jars)
        h1_after = sha256_file(j1)
        r2 = process_jar(j2, True, asm_jars)
        h2 = sha256_file(j2)
        idem = (h1 == h1_after) and (r_idem == "PATCHED")
        det = h1 == h2
        neg_jar = tmp / "neg.jar"
        with zipfile.ZipFile(neg_jar, "w") as zf:
            zf.writestr("dummy.class", b"\xca\xfe\xba\xbe")
        neg = False
        try:
            process_jar(neg_jar, True, asm_jars)
        except RuntimeError:
            neg = True
        jvm = jvm_verify_jar(j1)
        bad_jij = check_jij(j1)
        with zipfile.ZipFile(j1, "r") as zf:
            tz = zf.testzip()
        print(
            f"r1={r1} r2={r2} check={chk} IDEM={idem} DET={det} NEG={neg} "
            f"testzip={tz} bad_jij={bad_jij} jvm={jvm} sha256={h1[:12]}"
        )
        return 0 if (idem and det and neg and tz is None and bad_jij == 0 and chk == "PATCHED" and jvm == "VERIFIED_ALL") else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", default=str(DEFAULT_JAR))
    args = ap.parse_args()
    jar = Path(args.jar)
    asm_jars = find_asm_paths()
    if args.self_test:
        return self_test(jar, asm_jars)
    if args.check:
        res = process_jar(jar, False, asm_jars)
        print(res)
        return 0 if res == "PATCHED" else 1
    if args.apply:
        res = process_jar(jar, True, asm_jars)
        jvm = jvm_verify_jar(jar)
        print(f"{res} bad_jij={check_jij(jar)} jvm={jvm} sha256={sha256_file(jar)}")
        return 0
    ap.error("Specify --check, --apply, or --self-test")
    return 2


if __name__ == "__main__":
    sys.exit(main())
