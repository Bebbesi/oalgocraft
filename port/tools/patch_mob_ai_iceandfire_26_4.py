#!/usr/bin/env python3
"""Fix mob AI, animation identity, pathfinding, NaN math, and tick-loop CPU bugs in IceAndFire-Suite-26.4.jar.

Targets (mob-ai-3 audit):
  Dragons:
    1. EntityDragonBase:
       - Initialize all 9 static ANIMATION_* fields once in <clinit> (ANIMATION_FIRECHARGE=30)
         and remove clobbering reassignment in <init> (Animation uses reference identity ==).
       - Remove duplicate Profiler.get().pop() in tick() (corrupts MC/Spark profiler stack).
       - Guard Attributes.STEP_HEIGHT.setBaseValue(maxUpStep()) in tick() so it only writes on change.
       - Guard refreshDimensions() in tick() so it only runs when scale != lastScale.
       - Fix inverted if (BlockState.isAir()) -> if (!BlockState.isAir()) in spawnGroundEffects().
       - Fix roar() AABB.expandTowards(size,size,size) -> AABB.inflate(size,size,size).
    2. EntityFireDragon / EntityIceDragon / EntityLightningDragon:
       - Remove static ANIMATION_* = Animation.create(...) clobbering from <init>.
    3. IafDragonLogic:
       - Fix updateDragonServer() tackle/flying-melee AABB.expandTowards -> AABB.inflate.
    4. IafDragonFlightManager$FlightMoveHelper:
       - Guard planeDist == 0 division (NaN) and speedModifier == 0 division (Infinity snap).
    5. IafDragonFlightManager$PlayerFlightMoveHelper:
       - Fix Math.atan2(normalized.x, normalized.y) -> Math.atan2(normalized.x, normalized.z).
    6. DragonUtils:
       - Fix riderLookingAtEntity() Optional.orElse(Vec3.ZERO) -> Optional.orElse(null).
    7. DragonAIMate:
       - Add canContinueToUse() delegating to continueExecuting() (eliminates 180^3 entity scan every tick).
    8. AdvancedPathNavigate:
       - Allocate debug HashSet<BlockPos> in followThePath() only when isTracking is true.
  Sea Serpents:
    9. EntitySeaSerpent:
       - Remove jumpCooldown++ in aiStep() (cancelled tick() jumpCooldown--, freezing cooldown forever).
       - Guard refreshDimensions() in tick() on scale != lastScale.
       - Guard spawnParticlesAroundEntity() in tick() with level().isClientSide().
       - Rewrite pushEntities() without per-tick Stream/lambda allocations.
       - Rewrite breakBlock() as server-only, every-4-ticks, MutableBlockPos, block-type-before-getShape.
       - Guard division by zero (NaN deltaMovement) in doSplashDamage() and moveJumping().
       - Fix isTouchingMob() AABB.expandTowards(1,1,1) -> AABB.inflate(1,1,1).
   10. SeaSerpentAIMeleeJump:
       - Require dolphin.jumpCooldown <= 0 in canUse().
       - Throttle far-target moveTo() in start() (only when nav is done or every 8 ticks).
   11. SeaSerpentAIAttackMelee:
       - Throttle failed createPath() retries in canUse() using delayCounter (4 + rand(7)).
  Gorgons & Statues:
   12. EntityGorgon:
       - Initialize static ANIMATION_SCARE (30) / ANIMATION_HIT (10) once in <clinit>; remove from <init>.
   13. EntityStoneStatue:
       - Fix tick() dimension check to compare against trappedWidth/Height * getIafScale()
         (eliminates infinite refreshDimensions() every tick for scaled statues).
       - Fix readAdditionalSaveData() getByteOr("CrackAmount") -> getIntOr("CrackAmount") matching putInt.
  Cyclops:
   14. EntityCyclops:
       - Initialize static ANIMATION_STOMP/EATPLAYER/KICK/ROAR once in <clinit>; remove from <init>.
       - Fix inverted if (BlockState.isAir()) -> if (!BlockState.isAir()) in aiStep().
       - Rewrite breakBlock() as server-only, every-4-ticks, MutableBlockPos, block-type-before-getShape.
   15. CyclopsAIAttackMelee:
       - Skip doHurtTarget() while an active attack animation is already playing.
   16. CyclopsAITargetSheepPlayers:
       - Override canUse() to return false (eliminates wasted per-tick player scan).
  Sirens:
   17. EntitySiren:
       - Fix ANIMATION_PULL attackmotionX copy-paste Vec3.z -> Vec3.x in aiStep().
   18. EntitySiren$SwimmingMoveHelper:
       - Guard distanceWithY == 0 division (NaN velocity) in tick().
   19. SirenAIFindWaterTarget:
       - Do not stop active navigation paths 50% of every tick in canUse().
  Shared static Animation identity fix (same root cause as Dragons/Gorgon/Cyclops):
   20. EntityGhost / EntityHippogryph / EntityHippocampus:
       - Move static ANIMATION_* = Animation.create(...) from <init> to <clinit>.

Uses OW2 ASM 9.x ClassReader.EXPAND_FRAMES + explicit FrameNode(F_NEW) + ClassWriter.COMPUTE_MAXS.
Validated with CheckClassAdapter, BasicVerifier, and real JVM `java -Xverify:all` (when MC server libs exist).
Deterministic, idempotent, preserves ZIP_STORED on META-INF/jarjar/*.jar entries.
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

from jar_tools import find_asm_classpath, find_java_tool, sha256_file, verify_zip_integrity

PKG = "com/github/alexthe666/iceandfire/"
TARGETS = [
    PKG + "entity/EntityDragonBase.class",
    PKG + "entity/EntityFireDragon.class",
    PKG + "entity/EntityIceDragon.class",
    PKG + "entity/EntityLightningDragon.class",
    PKG + "entity/IafDragonLogic.class",
    PKG + "entity/IafDragonFlightManager$FlightMoveHelper.class",
    PKG + "entity/IafDragonFlightManager$PlayerFlightMoveHelper.class",
    PKG + "entity/util/DragonUtils.class",
    PKG + "entity/ai/DragonAIMate.class",
    PKG + "pathfinding/raycoms/AdvancedPathNavigate.class",
    PKG + "entity/EntitySeaSerpent.class",
    PKG + "entity/ai/SeaSerpentAIMeleeJump.class",
    PKG + "entity/ai/SeaSerpentAIAttackMelee.class",
    PKG + "entity/EntityGorgon.class",
    PKG + "entity/EntityStoneStatue.class",
    PKG + "entity/EntityCyclops.class",
    PKG + "entity/ai/CyclopsAIAttackMelee.class",
    PKG + "entity/ai/CyclopsAITargetSheepPlayers.class",
    PKG + "entity/EntitySiren.class",
    PKG + "entity/EntitySiren$SwimmingMoveHelper.class",
    PKG + "entity/ai/SirenAIFindWaterTarget.class",
    PKG + "entity/EntityGhost.class",
    PKG + "entity/EntityHippogryph.class",
    PKG + "entity/EntityHippocampus.class",
]

PATCHER_JAVA = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class IceAndFireMobAiPatcher {
    private static final String MARKER = "oalgo$mobAiFixed";
    private static final String ANIM = "dev/vladeezyy/rampart/animation/Animation";
    private static final String ANIM_DESC = "L" + ANIM + ";";
    private static final String ENTITY = "net/minecraft/world/entity/Entity";
    private static final String LIVING = "net/minecraft/world/entity/LivingEntity";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String MUTABLE_POS = "net/minecraft/core/BlockPos$MutableBlockPos";
    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String AABB = "net/minecraft/world/phys/AABB";
    private static final String VEC3 = "net/minecraft/world/phys/Vec3";
    private static final String ATTR_INST = "net/minecraft/world/entity/ai/attributes/AttributeInstance";
    private static final String DRAGON_BASE = "com/github/alexthe666/iceandfire/entity/EntityDragonBase";
    private static final String SEA_SERPENT = "com/github/alexthe666/iceandfire/entity/EntitySeaSerpent";
    private static final String GORGON = "com/github/alexthe666/iceandfire/entity/EntityGorgon";
    private static final String STATUE = "com/github/alexthe666/iceandfire/entity/EntityStoneStatue";
    private static final String CYCLOPS = "com/github/alexthe666/iceandfire/entity/EntityCyclops";
    private static final String SIREN = "com/github/alexthe666/iceandfire/entity/EntitySiren";
    private static final String GHOST = "com/github/alexthe666/iceandfire/entity/EntityGhost";
    private static final String HIPPOGRYPH = "com/github/alexthe666/iceandfire/entity/EntityHippogryph";
    private static final String HIPPOCAMPUS = "com/github/alexthe666/iceandfire/entity/EntityHippocampus";
    private static final String PART = "com/github/alexthe666/iceandfire/entity/EntityMutlipartPart";
    private static final String FLIGHT_MOVE = "com/github/alexthe666/iceandfire/entity/IafDragonFlightManager$FlightMoveHelper";
    private static final String PLAYER_FLIGHT_MOVE = "com/github/alexthe666/iceandfire/entity/IafDragonFlightManager$PlayerFlightMoveHelper";
    private static final String SIREN_SWIM = "com/github/alexthe666/iceandfire/entity/EntitySiren$SwimmingMoveHelper";
    private static final String ADV_NAV = "com/github/alexthe666/iceandfire/pathfinding/raycoms/AdvancedPathNavigate";
    private static final String DRAGON_LOGIC = "com/github/alexthe666/iceandfire/entity/IafDragonLogic";
    private static final String DRAGON_UTILS = "com/github/alexthe666/iceandfire/entity/util/DragonUtils";
    private static final String DRAGON_MATE = "com/github/alexthe666/iceandfire/entity/ai/DragonAIMate";
    private static final String SS_MELEE_JUMP = "com/github/alexthe666/iceandfire/entity/ai/SeaSerpentAIMeleeJump";
    private static final String SS_MELEE = "com/github/alexthe666/iceandfire/entity/ai/SeaSerpentAIAttackMelee";
    private static final String CYCLOPS_MELEE = "com/github/alexthe666/iceandfire/entity/ai/CyclopsAIAttackMelee";
    private static final String CYCLOPS_SHEEP = "com/github/alexthe666/iceandfire/entity/ai/CyclopsAITargetSheepPlayers";
    private static final String SIREN_WATER = "com/github/alexthe666/iceandfire/entity/ai/SirenAIFindWaterTarget";
    private static final String FIRE_DRAGON = "com/github/alexthe666/iceandfire/entity/EntityFireDragon";
    private static final String ICE_DRAGON = "com/github/alexthe666/iceandfire/entity/EntityIceDragon";
    private static final String LIGHTNING_DRAGON = "com/github/alexthe666/iceandfire/entity/EntityLightningDragon";
    private static final String I_ANIMATED = "dev/vladeezyy/rampart/animation/IAnimatedEntity";
    private static final String PARTICLE_OPTS = "net/minecraft/core/particles/ParticleOptions";

    private static final Object[] EMPTY_OBJ = new Object[0];

    private static boolean hasField(ClassNode cn, String name) {
        if (cn.fields == null) return false;
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return true;
        }
        return false;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return true;
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static void addMarker(ClassNode cn) {
        if (!hasField(cn, MARKER)) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                MARKER, "Z", null, 1));
        }
    }

    private static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    private static AbstractInsnNode pushInt(int v) {
        if (v >= -1 && v <= 5) return new InsnNode(Opcodes.ICONST_0 + v);
        if (v >= Byte.MIN_VALUE && v <= Byte.MAX_VALUE) return new IntInsnNode(Opcodes.BIPUSH, v);
        return new IntInsnNode(Opcodes.SIPUSH, v);
    }

    private static int readIntConst(AbstractInsnNode in) {
        if (in == null) return Integer.MIN_VALUE;
        int op = in.getOpcode();
        if (op >= Opcodes.ICONST_0 && op <= Opcodes.ICONST_5) return op - Opcodes.ICONST_0;
        if (op == Opcodes.BIPUSH || op == Opcodes.SIPUSH) return ((IntInsnNode) in).operand;
        return Integer.MIN_VALUE;
    }

    private static boolean isAnimCreateTriple(AbstractInsnNode in) {
        if (readIntConst(in) == Integer.MIN_VALUE) return false;
        AbstractInsnNode n1 = nextReal(in);
        if (!(n1 instanceof MethodInsnNode mi)
                || mi.getOpcode() != Opcodes.INVOKESTATIC
                || !ANIM.equals(mi.owner)
                || !"create".equals(mi.name)
                || !("(I)" + ANIM_DESC).equals(mi.desc)) return false;
        AbstractInsnNode n2 = nextReal(n1);
        return n2 instanceof FieldInsnNode fi
                && fi.getOpcode() == Opcodes.PUTSTATIC
                && fi.name.startsWith("ANIMATION_")
                && ANIM_DESC.equals(fi.desc);
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode in) {
        AbstractInsnNode c = in.getNext();
        while (c != null && (c instanceof LineNumberNode || c instanceof LabelNode || c instanceof FrameNode)) {
            c = c.getNext();
        }
        return c;
    }

    private static int removeAnimCreateFromInit(ClassNode cn) {
        int removed = 0;
        for (MethodNode mn : cn.methods) {
            if (!"<init>".equals(mn.name)) continue;
            for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; ) {
                if (isAnimCreateTriple(in)) {
                    AbstractInsnNode n1 = nextReal(in);
                    AbstractInsnNode n2 = nextReal(n1);
                    AbstractInsnNode after = n2.getNext();
                    mn.instructions.remove(in);
                    mn.instructions.remove(n1);
                    mn.instructions.remove(n2);
                    removed++;
                    in = after;
                } else {
                    in = in.getNext();
                }
            }
        }
        return removed;
    }

    private static void initAnimsInClinit(ClassNode cn, String[][] fieldAndDuration) {
        MethodNode clinit = null;
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name) && "()V".equals(mn.desc)) {
                clinit = mn;
                break;
            }
        }
        if (clinit == null) {
            clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(clinit);
        }
        InsnList init = new InsnList();
        for (String[] pair : fieldAndDuration) {
            init.add(pushInt(Integer.parseInt(pair[1])));
            init.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ANIM, "create", "(I)" + ANIM_DESC, false));
            init.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, pair[0], ANIM_DESC));
        }
        AbstractInsnNode insertBefore = null;
        for (AbstractInsnNode in = clinit.instructions.getLast(); in != null; in = in.getPrevious()) {
            if (in.getOpcode() == Opcodes.RETURN) {
                insertBefore = in;
                break;
            }
        }
        if (insertBefore == null) throw new IllegalStateException("No RETURN in " + cn.name + ".<clinit>");
        clinit.instructions.insertBefore(insertBefore, init);
    }

    private static int replaceExpandTowardsWithInflate(MethodNode mn) {
        int count = 0;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && AABB.equals(mi.owner)
                    && "expandTowards".equals(mi.name)
                    && "(DDD)Lnet/minecraft/world/phys/AABB;".equals(mi.desc)) {
                mi.name = "inflate";
                count++;
            }
        }
        return count;
    }

    private static int invertIsAirBranch(MethodNode mn, int expectedHits) {
        int count = 0;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && BLOCK_STATE.equals(mi.owner)
                    && "isAir".equals(mi.name)
                    && "()Z".equals(mi.desc)) {
                AbstractInsnNode br = nextReal(mi);
                if (br instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    ji.setOpcode(Opcodes.IFNE);
                    count++;
                }
            }
        }
        if (count != expectedHits) {
            throw new IllegalStateException("Expected " + expectedHits + " inverted isAir branches in " + mn.name + ", got " + count);
        }
        return count;
    }

    // ---- Helper method builders (explicit F_NEW frames!) ----

    private static MethodNode makeStatic(String name, String desc, InsnList code) {
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, name, desc, null, null);
        mn.instructions.add(code);
        return mn;
    }

    private static void addDragonHelpers(ClassNode cn) {
        if (!hasMethod(cn, "oalgo$setStepHeightIfChanged", "(L" + ATTR_INST + ";D)V")) {
            InsnList il = new InsnList();
            LabelNode done = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATTR_INST, "getBaseValue", "()D", false));
            il.add(new VarInsnNode(Opcodes.DLOAD, 1));
            il.add(new InsnNode(Opcodes.DCMPL));
            il.add(new JumpInsnNode(Opcodes.IFEQ, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.DLOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATTR_INST, "setBaseValue", "(D)V", false));
            il.add(done);
            il.add(fNew(new Object[]{ATTR_INST, Opcodes.DOUBLE}, EMPTY_OBJ));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(makeStatic("oalgo$setStepHeightIfChanged", "(L" + ATTR_INST + ";D)V", il));
        }
        if (!hasMethod(cn, "oalgo$maybeRefreshDimensions", "(L" + DRAGON_BASE + ";)V")) {
            InsnList il = new InsnList();
            LabelNode done = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DRAGON_BASE, "getRenderSize", "()F", false));
            il.add(new LdcInsnNode(0.35f));
            il.add(new InsnNode(Opcodes.FMUL));
            il.add(new LdcInsnNode(7.0f));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(FF)F", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, DRAGON_BASE, "lastScale", "F"));
            il.add(new InsnNode(Opcodes.FCMPL));
            il.add(new JumpInsnNode(Opcodes.IFEQ, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DRAGON_BASE, "refreshDimensions", "()V", false));
            il.add(done);
            il.add(fNew(new Object[]{DRAGON_BASE}, EMPTY_OBJ));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(makeStatic("oalgo$maybeRefreshDimensions", "(L" + DRAGON_BASE + ";)V", il));
        }
    }

    private static void addSeaSerpentHelpers(ClassNode cn) {
        if (!hasMethod(cn, "oalgo$maybeRefreshDimensions", "(L" + SEA_SERPENT + ";)V")) {
            InsnList il = new InsnList();
            LabelNode done = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SEA_SERPENT, "getSeaSerpentScale", "()F", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, SEA_SERPENT, "lastScale", "F"));
            il.add(new InsnNode(Opcodes.FCMPL));
            il.add(new JumpInsnNode(Opcodes.IFEQ, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SEA_SERPENT, "refreshDimensions", "()V", false));
            il.add(done);
            il.add(fNew(new Object[]{SEA_SERPENT}, EMPTY_OBJ));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(makeStatic("oalgo$maybeRefreshDimensions", "(L" + SEA_SERPENT + ";)V", il));
        }
        if (!hasMethod(cn, "oalgo$spawnParticlesClient", "(L" + SEA_SERPENT + ";L" + PARTICLE_OPTS + ";L" + ENTITY + ";I)V")) {
            InsnList il = new InsnList();
            LabelNode done = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SEA_SERPENT, "level", "()L" + LEVEL + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SEA_SERPENT, "spawnParticlesAroundEntity", "(L" + PARTICLE_OPTS + ";L" + ENTITY + ";I)V", false));
            il.add(done);
            il.add(fNew(new Object[]{SEA_SERPENT, PARTICLE_OPTS, ENTITY, Opcodes.INTEGER}, EMPTY_OBJ));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(makeStatic("oalgo$spawnParticlesClient", "(L" + SEA_SERPENT + ";L" + PARTICLE_OPTS + ";L" + ENTITY + ";I)V", il));
        }
        if (!hasMethod(cn, "oalgo$safeDiv", "(DF)D")) {
            InsnList il = new InsnList();
            LabelNode retZero = new LabelNode();
            il.add(new VarInsnNode(Opcodes.FLOAD, 2));
            il.add(new LdcInsnNode(1.0e-4f));
            il.add(new InsnNode(Opcodes.FCMPL));
            il.add(new JumpInsnNode(Opcodes.IFLE, retZero));
            il.add(new VarInsnNode(Opcodes.DLOAD, 0));
            il.add(new VarInsnNode(Opcodes.FLOAD, 2));
            il.add(new InsnNode(Opcodes.F2D));
            il.add(new InsnNode(Opcodes.DDIV));
            il.add(new InsnNode(Opcodes.DRETURN));
            il.add(retZero);
            il.add(fNew(new Object[]{Opcodes.DOUBLE, Opcodes.FLOAT}, EMPTY_OBJ));
            il.add(new InsnNode(Opcodes.DCONST_0));
            il.add(new InsnNode(Opcodes.DRETURN));
            cn.methods.add(makeStatic("oalgo$safeDiv", "(DF)D", il));
        }
    }

    private static void patchClass(ClassNode cn) {
        String name = cn.name;
        if (hasField(cn, MARKER)) return;

        switch (name) {
            case DRAGON_BASE -> {
                addDragonHelpers(cn);
                int rem = removeAnimCreateFromInit(cn);
                if (rem != 1) throw new IllegalStateException("EntityDragonBase.<init>: expected 1 ANIMATION_EAT create, got " + rem);
                initAnimsInClinit(cn, new String[][]{
                    {"ANIMATION_EAT", "20"},
                    {"ANIMATION_SPEAK", "20"},
                    {"ANIMATION_BITE", "35"},
                    {"ANIMATION_SHAKEPREY", "65"},
                    {"ANIMATION_TAILWHACK", "40"},
                    {"ANIMATION_FIRECHARGE", "30"},
                    {"ANIMATION_WINGBLAST", "50"},
                    {"ANIMATION_ROAR", "40"},
                    {"ANIMATION_EPIC_ROAR", "60"},
                });
                MethodNode tick = findMethod(cn, "tick", "()V");
                // 1) Remove duplicate Profiler.get().pop()
                int popped = 0;
                for (AbstractInsnNode in = tick.instructions.getFirst(); in != null; in = in.getNext()) {
                    if (in instanceof MethodInsnNode mi
                            && mi.getOpcode() == Opcodes.INVOKESTATIC
                            && "net/minecraft/util/profiling/Profiler".equals(mi.owner)
                            && "get".equals(mi.name)) {
                        AbstractInsnNode p1 = nextReal(mi);
                        if (p1 instanceof MethodInsnNode pm && "pop".equals(pm.name)) {
                            AbstractInsnNode g2 = nextReal(pm);
                            if (g2 instanceof MethodInsnNode gm
                                    && gm.getOpcode() == Opcodes.INVOKESTATIC
                                    && "net/minecraft/util/profiling/Profiler".equals(gm.owner)
                                    && "get".equals(gm.name)) {
                                AbstractInsnNode p2 = nextReal(gm);
                                if (p2 instanceof MethodInsnNode pm2 && "pop".equals(pm2.name)) {
                                    tick.instructions.remove(gm);
                                    tick.instructions.remove(pm2);
                                    popped++;
                                    break;
                                }
                            }
                        }
                    }
                }
                if (popped != 1) throw new IllegalStateException("EntityDragonBase.tick: expected duplicate Profiler.pop()");
                // 2) Guard refreshDimensions()
                int rd = 0;
                for (AbstractInsnNode in = tick.instructions.getFirst(); in != null; in = in.getNext()) {
                    if (in instanceof MethodInsnNode mi
                            && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && DRAGON_BASE.equals(mi.owner)
                            && "refreshDimensions".equals(mi.name)
                            && "()V".equals(mi.desc)) {
                        tick.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, DRAGON_BASE, "oalgo$maybeRefreshDimensions", "(L" + DRAGON_BASE + ";)V", false));
                        rd++;
                    }
                }
                if (rd != 1) throw new IllegalStateException("EntityDragonBase.tick: expected 1 refreshDimensions, got " + rd);
                // 3) Guard STEP_HEIGHT.setBaseValue(double)
                int sh = 0;
                for (AbstractInsnNode in = tick.instructions.getFirst(); in != null; in = in.getNext()) {
                    if (in instanceof MethodInsnNode mi
                            && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && ATTR_INST.equals(mi.owner)
                            && "setBaseValue".equals(mi.name)
                            && "(D)V".equals(mi.desc)) {
                        tick.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, DRAGON_BASE, "oalgo$setStepHeightIfChanged", "(L" + ATTR_INST + ";D)V", false));
                        sh++;
                    }
                }
                if (sh != 1) throw new IllegalStateException("EntityDragonBase.tick: expected 1 setBaseValue, got " + sh);
                // 4) Fix inverted isAir() in spawnGroundEffects()
                invertIsAirBranch(findMethod(cn, "spawnGroundEffects", "()V"), 1);
                // 5) Fix expandTowards -> inflate in roar()
                int exp = replaceExpandTowardsWithInflate(findMethod(cn, "roar", "()V"));
                if (exp != 2) throw new IllegalStateException("EntityDragonBase.roar: expected 2 expandTowards, got " + exp);
            }
            case FIRE_DRAGON, ICE_DRAGON, LIGHTNING_DRAGON -> {
                int rem = removeAnimCreateFromInit(cn);
                if (rem != 8) throw new IllegalStateException(name + ".<init>: expected 8 ANIMATION creates, got " + rem);
            }
            case DRAGON_LOGIC -> {
                int exp = replaceExpandTowardsWithInflate(findMethod(cn, "updateDragonServer", "()V"));
                if (exp != 2) throw new IllegalStateException("IafDragonLogic.updateDragonServer: expected 2 expandTowards, got " + exp);
            }
            case FLIGHT_MOVE -> {
                if (!hasMethod(cn, "oalgo$safeYDistMod", "(FD)D")) {
                    InsnList il = new InsnList();
                    LabelNode retZero = new LabelNode();
                    il.add(new VarInsnNode(Opcodes.DLOAD, 1));
                    il.add(new LdcInsnNode(1.0e-4d));
                    il.add(new InsnNode(Opcodes.DCMPL));
                    il.add(new JumpInsnNode(Opcodes.IFLE, retZero));
                    il.add(new InsnNode(Opcodes.DCONST_1));
                    il.add(new VarInsnNode(Opcodes.FLOAD, 0));
                    il.add(new LdcInsnNode(0.7f));
                    il.add(new InsnNode(Opcodes.FMUL));
                    il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "abs", "(F)F", false));
                    il.add(new InsnNode(Opcodes.F2D));
                    il.add(new VarInsnNode(Opcodes.DLOAD, 1));
                    il.add(new InsnNode(Opcodes.DDIV));
                    il.add(new InsnNode(Opcodes.DSUB));
                    il.add(new InsnNode(Opcodes.DRETURN));
                    il.add(retZero);
                    il.add(fNew(new Object[]{Opcodes.FLOAT, Opcodes.DOUBLE}, EMPTY_OBJ));
                    il.add(new InsnNode(Opcodes.DCONST_0));
                    il.add(new InsnNode(Opcodes.DRETURN));
                    cn.methods.add(makeStatic("oalgo$safeYDistMod", "(FD)D", il));
                }
                if (!hasMethod(cn, "oalgo$safeAccelStep", "(D)F")) {
                    InsnList il = new InsnList();
                    LabelNode retOne = new LabelNode();
                    il.add(new VarInsnNode(Opcodes.DLOAD, 0));
                    il.add(new LdcInsnNode(1.0e-4d));
                    il.add(new InsnNode(Opcodes.DCMPL));
                    il.add(new JumpInsnNode(Opcodes.IFLE, retOne));
                    il.add(new LdcInsnNode(1.8f));
                    il.add(new VarInsnNode(Opcodes.DLOAD, 0));
                    il.add(new InsnNode(Opcodes.D2F));
                    il.add(new InsnNode(Opcodes.FDIV));
                    il.add(new InsnNode(Opcodes.FRETURN));
                    il.add(retOne);
                    il.add(fNew(new Object[]{Opcodes.DOUBLE}, EMPTY_OBJ));
                    il.add(new InsnNode(Opcodes.FCONST_1));
                    il.add(new InsnNode(Opcodes.FRETURN));
                    cn.methods.add(makeStatic("oalgo$safeAccelStep", "(D)F", il));
                }
                MethodNode tick = findMethod(cn, "tick", "()V");
                // Replace `DCONST_1; FLOAD 2; LDC 0.7F; FMUL; Mth.abs; F2D; DLOAD 4; DDIV; DSUB`
                int yFix = 0, sFix = 0;
                for (AbstractInsnNode in = tick.instructions.getFirst(); in != null; in = in.getNext()) {
                    if (in.getOpcode() == Opcodes.DCONST_1) {
                        AbstractInsnNode a1 = nextReal(in);
                        AbstractInsnNode a2 = a1 == null ? null : nextReal(a1);
                        AbstractInsnNode a3 = a2 == null ? null : nextReal(a2);
                        AbstractInsnNode a4 = a3 == null ? null : nextReal(a3);
                        AbstractInsnNode a5 = a4 == null ? null : nextReal(a4);
                        AbstractInsnNode a6 = a5 == null ? null : nextReal(a5);
                        AbstractInsnNode a7 = a6 == null ? null : nextReal(a6);
                        AbstractInsnNode a8 = a7 == null ? null : nextReal(a7);
                        if (a1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.FLOAD
                                && a2 instanceof LdcInsnNode l2 && Float.valueOf(0.7f).equals(l2.cst)
                                && a3 != null && a3.getOpcode() == Opcodes.FMUL
                                && a4 instanceof MethodInsnNode m4 && "abs".equals(m4.name)
                                && a5 != null && a5.getOpcode() == Opcodes.F2D
                                && a6 instanceof VarInsnNode v6 && v6.getOpcode() == Opcodes.DLOAD
                                && a7 != null && a7.getOpcode() == Opcodes.DDIV
                                && a8 != null && a8.getOpcode() == Opcodes.DSUB) {
                            tick.instructions.remove(in);
                            tick.instructions.remove(a2);
                            tick.instructions.remove(a3);
                            tick.instructions.remove(a4);
                            tick.instructions.remove(a5);
                            tick.instructions.remove(a7);
                            tick.instructions.set(a8, new MethodInsnNode(Opcodes.INVOKESTATIC, FLIGHT_MOVE, "oalgo$safeYDistMod", "(FD)D", false));
                            yFix++;
                            break;
                        }
                    }
                }
                for (AbstractInsnNode in = tick.instructions.getFirst(); in != null; in = in.getNext()) {
                    if (in instanceof LdcInsnNode ld && Float.valueOf(1.8f).equals(ld.cst)) {
                        AbstractInsnNode a1 = nextReal(ld);
                        AbstractInsnNode a2 = a1 == null ? null : nextReal(a1);
                        AbstractInsnNode a3 = a2 == null ? null : nextReal(a2);
                        AbstractInsnNode a4 = a3 == null ? null : nextReal(a3);
                        if (a1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 0
                                && a2 instanceof FieldInsnNode f2 && "speedModifier".equals(f2.name)
                                && a3 != null && a3.getOpcode() == Opcodes.D2F
                                && a4 != null && a4.getOpcode() == Opcodes.FDIV) {
                            tick.instructions.remove(ld);
                            tick.instructions.remove(a3);
                            tick.instructions.set(a4, new MethodInsnNode(Opcodes.INVOKESTATIC, FLIGHT_MOVE, "oalgo$safeAccelStep", "(D)F", false));
                            sFix++;
                            break;
                        }
                    }
                }
                if (yFix != 1 || sFix != 1) {
                    throw new IllegalStateException("FlightMoveHelper.tick: yFix=" + yFix + " sFix=" + sFix);
                }
            }
            case PLAYER_FLIGHT_MOVE -> {
                MethodNode tick = findMethod(cn, "tick", "()V");
                int fixed = 0;
                for (AbstractInsnNode in = tick.instructions.getFirst(); in != null; in = in.getNext()) {
                    if (in instanceof MethodInsnNode mi
                            && mi.getOpcode() == Opcodes.INVOKESTATIC
                            && "java/lang/Math".equals(mi.owner)
                            && "atan2".equals(mi.name)
                            && "(DD)D".equals(mi.desc)) {
                        AbstractInsnNode prev = mi.getPrevious();
                        while (prev != null && (prev instanceof LineNumberNode || prev instanceof LabelNode || prev instanceof FrameNode)) {
                            prev = prev.getPrevious();
                        }
                        if (prev instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && VEC3.equals(fi.owner) && "y".equals(fi.name)) {
                            fi.name = "z";
                            fixed++;
                        }
                    }
                }
                if (fixed != 1) throw new IllegalStateException("PlayerFlightMoveHelper.tick: expected 1 atan2 Vec3.y, got " + fixed);
            }
            case DRAGON_UTILS -> {
                MethodNode m = findMethod(cn, "riderLookingAtEntity", "(L" + LIVING + ";L" + LIVING + ";D)L" + LIVING + ";");
                int fixed = 0;
                for (AbstractInsnNode in = m.instructions.getFirst(); in != null; in = in.getNext()) {
                    if (in instanceof FieldInsnNode fi
                            && fi.getOpcode() == Opcodes.GETSTATIC
                            && VEC3.equals(fi.owner)
                            && "ZERO".equals(fi.name)) {
                        AbstractInsnNode nxt = nextReal(fi);
                        if (nxt instanceof MethodInsnNode mi && "java/util/Optional".equals(mi.owner) && "orElse".equals(mi.name)) {
                            m.instructions.set(fi, new InsnNode(Opcodes.ACONST_NULL));
                            fixed++;
                        }
                    }
                }
                if (fixed != 1) throw new IllegalStateException("DragonUtils.riderLookingAtEntity: expected 1 Optional.orElse(Vec3.ZERO), got " + fixed);
            }
            case DRAGON_MATE -> {
                if (!hasMethod(cn, "canContinueToUse", "()Z")) {
                    MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, "canContinueToUse", "()Z", null, null);
                    LabelNode f = new LabelNode();
                    mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, DRAGON_MATE, "targetMate", "L" + DRAGON_BASE + ";"));
                    mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, f));
                    mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DRAGON_MATE, "continueExecuting", "()Z", false));
                    mn.instructions.add(new InsnNode(Opcodes.IRETURN));
                    mn.instructions.add(f);
                    mn.instructions.add(fNew(new Object[]{DRAGON_MATE}, EMPTY_OBJ));
                    mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
                    mn.instructions.add(new InsnNode(Opcodes.IRETURN));
                    cn.methods.add(mn);
                }
            }
            case ADV_NAV -> {
                if (!hasMethod(cn, "oalgo$newSetIfTracking", "(Z)Ljava/util/HashSet;")) {
                    InsnList il = new InsnList();
                    LabelNode retNull = new LabelNode();
                    il.add(new VarInsnNode(Opcodes.ILOAD, 0));
                    il.add(new JumpInsnNode(Opcodes.IFEQ, retNull));
                    il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashSet"));
                    il.add(new InsnNode(Opcodes.DUP));
                    il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashSet", "<init>", "()V", false));
                    il.add(new InsnNode(Opcodes.ARETURN));
                    il.add(retNull);
                    il.add(fNew(new Object[]{Opcodes.INTEGER}, EMPTY_OBJ));
                    il.add(new InsnNode(Opcodes.ACONST_NULL));
                    il.add(new InsnNode(Opcodes.ARETURN));
                    cn.methods.add(makeStatic("oalgo$newSetIfTracking", "(Z)Ljava/util/HashSet;", il));
                }
                MethodNode fp = findMethod(cn, "followThePath", "()V");
                int fixed = 0;
                for (AbstractInsnNode in = fp.instructions.getFirst(); in != null; in = in.getNext()) {
                    if (in instanceof TypeInsnNode ti
                            && ti.getOpcode() == Opcodes.NEW
                            && "java/util/HashSet".equals(ti.desc)) {
                        AbstractInsnNode a1 = nextReal(ti);
                        AbstractInsnNode a2 = a1 == null ? null : nextReal(a1);
                        if (a1 != null && a1.getOpcode() == Opcodes.DUP
                                && a2 instanceof MethodInsnNode mi
                                && mi.getOpcode() == Opcodes.INVOKESPECIAL
                                && "java/util/HashSet".equals(mi.owner)
                                && "<init>".equals(mi.name)) {
                            fp.instructions.set(ti, new VarInsnNode(Opcodes.ILOAD, 4));
                            fp.instructions.remove(a1);
                            fp.instructions.set(a2, new MethodInsnNode(Opcodes.INVOKESTATIC, ADV_NAV, "oalgo$newSetIfTracking", "(Z)Ljava/util/HashSet;", false));
                            fixed++;
                            break;
                        }
                    }
                }
                if (fixed != 1) throw new IllegalStateException("AdvancedPathNavigate.followThePath: expected 1 HashSet alloc, got " + fixed);
            }
            case SEA_SERPENT -> {
                addSeaSerpentHelpers(cn);
                // 1) Remove jumpCooldown++ in aiStep()
                MethodNode aiStep = findMethod(cn, "aiStep", "()V");
                int jcRemoved = 0;
                for (AbstractInsnNode in = aiStep.instructions.getFirst(); in != null; in = in.getNext()) {
                    if (in instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0) {
                        AbstractInsnNode a1 = nextReal(v0);
                        AbstractInsnNode a2 = a1 == null ? null : nextReal(a1);
                        AbstractInsnNode a3 = a2 == null ? null : nextReal(a2);
                        AbstractInsnNode a4 = a3 == null ? null : nextReal(a3);
                        AbstractInsnNode a5 = a4 == null ? null : nextReal(a4);
                        if (a1 != null && a1.getOpcode() == Opcodes.DUP
                                && a2 instanceof FieldInsnNode f2 && f2.getOpcode() == Opcodes.GETFIELD && "jumpCooldown".equals(f2.name)
                                && a3 != null && a3.getOpcode() == Opcodes.ICONST_1
                                && a4 != null && a4.getOpcode() == Opcodes.IADD
                                && a5 instanceof FieldInsnNode f5 && f5.getOpcode() == Opcodes.PUTFIELD && "jumpCooldown".equals(f5.name)) {
                            aiStep.instructions.remove(v0);
                            aiStep.instructions.remove(a1);
                            aiStep.instructions.remove(a2);
                            aiStep.instructions.remove(a3);
                            aiStep.instructions.remove(a4);
                            aiStep.instructions.remove(a5);
                            jcRemoved++;
                            break;
                        }
                    }
                }
                if (jcRemoved != 1) throw new IllegalStateException("EntitySeaSerpent.aiStep: expected jumpCooldown++");
                // 2) Guard refreshDimensions() and spawnParticlesAroundEntity() in tick()
                MethodNode tick = findMethod(cn, "tick", "()V");
                int rd = 0, sp = 0;
                for (AbstractInsnNode in = tick.instructions.getFirst(); in != null; ) {
                    AbstractInsnNode next = in.getNext();
                    if (in instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL && SEA_SERPENT.equals(mi.owner) && "refreshDimensions".equals(mi.name)) {
                        tick.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, SEA_SERPENT, "oalgo$maybeRefreshDimensions", "(L" + SEA_SERPENT + ";)V", false));
                        rd++;
                    } else if (in instanceof MethodInsnNode mi && (mi.getOpcode() == Opcodes.INVOKEVIRTUAL || mi.getOpcode() == Opcodes.INVOKESPECIAL) && SEA_SERPENT.equals(mi.owner) && "spawnParticlesAroundEntity".equals(mi.name)) {
                        tick.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, SEA_SERPENT, "oalgo$spawnParticlesClient", "(L" + SEA_SERPENT + ";L" + PARTICLE_OPTS + ";L" + ENTITY + ";I)V", false));
                        sp++;
                    }
                    in = next;
                }
                if (rd != 1 || sp != 1) throw new IllegalStateException("EntitySeaSerpent.tick: rd=" + rd + " sp=" + sp);
                // 3) Rewrite pushEntities() without Stream/lambdas
                rewriteSeaSerpentPushEntities(findMethod(cn, "pushEntities", "()V"));
                // 4) Rewrite breakBlock() server-only, throttled every 4 ticks, MutableBlockPos, type-before-shape
                rewriteSeaSerpentBreakBlock(findMethod(cn, "breakBlock", "()V"));
                // 5) Guard DDIV by float f in doSplashDamage() and moveJumping()
                int d1 = replaceDivByFloatWithSafe(findMethod(cn, "doSplashDamage", "()V"));
                int d2 = replaceDivByFloatWithSafe(findMethod(cn, "moveJumping", "()V"));
                if (d1 != 2 || d2 != 2) throw new IllegalStateException("EntitySeaSerpent safeDiv: splash=" + d1 + " jump=" + d2);
                // 6) Fix expandTowards -> inflate in isTouchingMob()
                int exp = replaceExpandTowardsWithInflate(findMethod(cn, "isTouchingMob", "(L" + ENTITY + ";)Z"));
                if (exp != 2) throw new IllegalStateException("EntitySeaSerpent.isTouchingMob: expected 2 expandTowards, got " + exp);
            }
            case SS_MELEE_JUMP -> {
                // canUse(): add dolphin.jumpCooldown <= 0
                MethodNode canUse = findMethod(cn, "canUse", "()Z");
                canUse.instructions.clear();
                canUse.tryCatchBlocks.clear();
                if (canUse.localVariables != null) canUse.localVariables.clear();
                LabelNode retFalse = new LabelNode();
                canUse.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                canUse.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, SS_MELEE_JUMP, "dolphin", "L" + SEA_SERPENT + ";"));
                canUse.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, SEA_SERPENT, "jumpCooldown", "I"));
                canUse.instructions.add(new JumpInsnNode(Opcodes.IFGT, retFalse));
                canUse.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                canUse.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, SS_MELEE_JUMP, "dolphin", "L" + SEA_SERPENT + ";"));
                canUse.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SEA_SERPENT, "getTarget", "()L" + LIVING + ";", false));
                canUse.instructions.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
                canUse.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                canUse.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, SS_MELEE_JUMP, "dolphin", "L" + SEA_SERPENT + ";"));
                canUse.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                canUse.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, SS_MELEE_JUMP, "dolphin", "L" + SEA_SERPENT + ";"));
                canUse.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SEA_SERPENT, "getTarget", "()L" + LIVING + ";", false));
                canUse.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SEA_SERPENT, "shouldUseJumpAttack", "(L" + LIVING + ";)Z", false));
                canUse.instructions.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));
                canUse.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                canUse.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, SS_MELEE_JUMP, "dolphin", "L" + SEA_SERPENT + ";"));
                canUse.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SEA_SERPENT, "onGround", "()Z", false));
                canUse.instructions.add(new JumpInsnNode(Opcodes.IFNE, retFalse));
                canUse.instructions.add(new InsnNode(Opcodes.ICONST_1));
                canUse.instructions.add(new InsnNode(Opcodes.IRETURN));
                canUse.instructions.add(retFalse);
                canUse.instructions.add(fNew(new Object[]{SS_MELEE_JUMP}, EMPTY_OBJ));
                canUse.instructions.add(new InsnNode(Opcodes.ICONST_0));
                canUse.instructions.add(new InsnNode(Opcodes.IRETURN));
                // start(): throttle far-target moveTo() via helper
                if (!hasMethod(cn, "oalgo$moveToThrottled", "(L" + SEA_SERPENT + ";L" + LIVING + ";D)Z")) {
                    InsnList il = new InsnList();
                    LabelNode doMove = new LabelNode();
                    il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SEA_SERPENT, "getNavigation", "()Lnet/minecraft/world/entity/ai/navigation/PathNavigation;", false));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/ai/navigation/PathNavigation", "isDone", "()Z", false));
                    il.add(new JumpInsnNode(Opcodes.IFNE, doMove));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    il.add(new FieldInsnNode(Opcodes.GETFIELD, SEA_SERPENT, "tickCount", "I"));
                    il.add(pushInt(7));
                    il.add(new InsnNode(Opcodes.IAND));
                    il.add(new JumpInsnNode(Opcodes.IFEQ, doMove));
                    il.add(new InsnNode(Opcodes.ICONST_0));
                    il.add(new InsnNode(Opcodes.IRETURN));
                    il.add(doMove);
                    il.add(fNew(new Object[]{SEA_SERPENT, LIVING, Opcodes.DOUBLE}, EMPTY_OBJ));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SEA_SERPENT, "getNavigation", "()Lnet/minecraft/world/entity/ai/navigation/PathNavigation;", false));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    il.add(new VarInsnNode(Opcodes.DLOAD, 2));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/ai/navigation/PathNavigation", "moveTo", "(L" + ENTITY + ";D)Z", false));
                    il.add(new InsnNode(Opcodes.IRETURN));
                    cn.methods.add(makeStatic("oalgo$moveToThrottled", "(L" + SEA_SERPENT + ";L" + LIVING + ";D)Z", il));
                }
                MethodNode start = findMethod(cn, "start", "()V");
                int mv = 0;
                for (AbstractInsnNode in = start.instructions.getFirst(); in != null; in = in.getNext()) {
                    if (in instanceof MethodInsnNode mi
                            && "net/minecraft/world/entity/ai/navigation/PathNavigation".equals(mi.owner)
                            && "moveTo".equals(mi.name)
                            && ("(L" + ENTITY + ";D)Z").equals(mi.desc)) {
                        // Replace `getNavigation()` before Entity/D with nothing by routing via static helper taking (EntitySeaSerpent, LivingEntity, D)
                        AbstractInsnNode prevNav = in.getPrevious();
                        while (prevNav != null && !(prevNav instanceof MethodInsnNode && "getNavigation".equals(((MethodInsnNode) prevNav).name))) {
                            prevNav = prevNav.getPrevious();
                        }
                        if (prevNav == null) throw new IllegalStateException("SeaSerpentAIMeleeJump.start: missing getNavigation()");
                        start.instructions.remove(prevNav);
                        start.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, SS_MELEE_JUMP, "oalgo$moveToThrottled", "(L" + SEA_SERPENT + ";L" + LIVING + ";D)Z", false));
                        mv++;
                        break;
                    }
                }
                if (mv != 1) throw new IllegalStateException("SeaSerpentAIMeleeJump.start: expected 1 moveTo, got " + mv);
            }
            case SS_MELEE -> {
                // Throttle createPath(target, 0) retries in canUse() using existing delayCounter field
                MethodNode canUse = findMethod(cn, "canUse", "()Z");
                canUse.instructions.clear();
                canUse.tryCatchBlocks.clear();
                if (canUse.localVariables != null) canUse.localVariables.clear();
                LabelNode retFalse = new LabelNode();
                LabelNode tryPath = new LabelNode();
                LabelNode retTrue = new LabelNode();
                // LivingEntity target = this.attacker.getTarget();
                canUse.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                canUse.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, SS_MELEE, "attacker", "L" + SEA_SERPENT + ";"));
                canUse.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SEA_SERPENT, "getTarget", "()L" + LIVING + ";", false));
                canUse.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
                canUse.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                canUse.instructions.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
                canUse.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                canUse.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, SS_MELEE, "attacker", "L" + SEA_SERPENT + ";"));
                canUse.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                canUse.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SEA_SERPENT, "shouldUseJumpAttack", "(L" + LIVING + ";)Z", false));
                canUse.instructions.add(new JumpInsnNode(Opcodes.IFEQ, tryPath));
                canUse.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                canUse.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, SS_MELEE, "attacker", "L" + SEA_SERPENT + ";"));
                canUse.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, SEA_SERPENT, "jumpCooldown", "I"));
                canUse.instructions.add(new JumpInsnNode(Opcodes.IFLE, retFalse));
                canUse.instructions.add(tryPath);
                canUse.instructions.add(fNew(new Object[]{SS_MELEE, LIVING}, EMPTY_OBJ));
                canUse.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                canUse.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING, "isAlive", "()Z", false));
                canUse.instructions.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));
                // if (--this.delayCounter > 0) return false;
                canUse.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                canUse.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                canUse.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, SS_MELEE, "delayCounter", "I"));
                canUse.instructions.add(new InsnNode(Opcodes.ICONST_1));
                canUse.instructions.add(new InsnNode(Opcodes.ISUB));
                canUse.instructions.add(new InsnNode(Opcodes.DUP_X1));
                canUse.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, SS_MELEE, "delayCounter", "I"));
                canUse.instructions.add(new JumpInsnNode(Opcodes.IFGT, retFalse));
                // this.path = this.attacker.getNavigation().createPath(target, 0);
                canUse.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                canUse.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                canUse.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, SS_MELEE, "attacker", "L" + SEA_SERPENT + ";"));
                canUse.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SEA_SERPENT, "getNavigation", "()Lnet/minecraft/world/entity/ai/navigation/PathNavigation;", false));
                canUse.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                canUse.instructions.add(new InsnNode(Opcodes.ICONST_0));
                canUse.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/ai/navigation/PathNavigation", "createPath", "(L" + ENTITY + ";I)Lnet/minecraft/world/level/pathfinder/Path;", false));
                canUse.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, SS_MELEE, "path", "Lnet/minecraft/world/level/pathfinder/Path;"));
                canUse.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                canUse.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, SS_MELEE, "path", "Lnet/minecraft/world/level/pathfinder/Path;"));
                canUse.instructions.add(new JumpInsnNode(Opcodes.IFNULL, new LabelNode()));
                // Easier: grab that label!
                AbstractInsnNode lastIf = canUse.instructions.getLast();
                LabelNode noPath = ((JumpInsnNode) lastIf).label;
                canUse.instructions.add(new InsnNode(Opcodes.ICONST_1));
                canUse.instructions.add(new InsnNode(Opcodes.IRETURN));
                canUse.instructions.add(noPath);
                canUse.instructions.add(fNew(new Object[]{SS_MELEE, LIVING}, EMPTY_OBJ));
                // if (reach >= distSqr) return true;
                canUse.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                canUse.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                canUse.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SS_MELEE, "getAttackReachSqr", "(L" + LIVING + ";)D", false));
                canUse.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                canUse.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, SS_MELEE, "attacker", "L" + SEA_SERPENT + ";"));
                canUse.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                canUse.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING, "getX", "()D", false));
                canUse.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                canUse.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING, "getBoundingBox", "()L" + AABB + ";", false));
                canUse.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "minY", "D"));
                canUse.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                canUse.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING, "getZ", "()D", false));
                canUse.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SEA_SERPENT, "distanceToSqr", "(DDD)D", false));
                canUse.instructions.add(new InsnNode(Opcodes.DCMPL));
                canUse.instructions.add(new JumpInsnNode(Opcodes.IFGE, retTrue));
                // delayCounter = 4 + attacker.getRandom().nextInt(7); return false;
                canUse.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                canUse.instructions.add(pushInt(4));
                canUse.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                canUse.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, SS_MELEE, "attacker", "L" + SEA_SERPENT + ";"));
                canUse.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SEA_SERPENT, "getRandom", "()Lnet/minecraft/util/RandomSource;", false));
                canUse.instructions.add(pushInt(7));
                canUse.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/util/RandomSource", "nextInt", "(I)I", true));
                canUse.instructions.add(new InsnNode(Opcodes.IADD));
                canUse.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, SS_MELEE, "delayCounter", "I"));
                canUse.instructions.add(retFalse);
                canUse.instructions.add(fNew(new Object[]{SS_MELEE, LIVING}, EMPTY_OBJ));
                canUse.instructions.add(new InsnNode(Opcodes.ICONST_0));
                canUse.instructions.add(new InsnNode(Opcodes.IRETURN));
                canUse.instructions.add(retTrue);
                canUse.instructions.add(fNew(new Object[]{SS_MELEE, LIVING}, EMPTY_OBJ));
                canUse.instructions.add(new InsnNode(Opcodes.ICONST_1));
                canUse.instructions.add(new InsnNode(Opcodes.IRETURN));
            }
            case GORGON -> {
                int rem = removeAnimCreateFromInit(cn);
                if (rem != 2) throw new IllegalStateException("EntityGorgon.<init>: expected 2 ANIMATION creates, got " + rem);
                initAnimsInClinit(cn, new String[][]{
                    {"ANIMATION_SCARE", "30"},
                    {"ANIMATION_HIT", "10"},
                });
            }
            case STATUE -> {
                if (!hasMethod(cn, "oalgo$scaledTrappedWidth", "(L" + STATUE + ";)F")) {
                    InsnList il = new InsnList();
                    il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STATUE, "getTrappedWidth", "()F", false));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STATUE, "getIafScale", "()F", false));
                    il.add(new InsnNode(Opcodes.FMUL));
                    il.add(new InsnNode(Opcodes.FRETURN));
                    cn.methods.add(makeStatic("oalgo$scaledTrappedWidth", "(L" + STATUE + ";)F", il));
                }
                if (!hasMethod(cn, "oalgo$scaledTrappedHeight", "(L" + STATUE + ";)F")) {
                    InsnList il = new InsnList();
                    il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STATUE, "getTrappedHeight", "()F", false));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STATUE, "getIafScale", "()F", false));
                    il.add(new InsnNode(Opcodes.FMUL));
                    il.add(new InsnNode(Opcodes.FRETURN));
                    cn.methods.add(makeStatic("oalgo$scaledTrappedHeight", "(L" + STATUE + ";)F", il));
                }
                MethodNode tick = findMethod(cn, "tick", "()V");
                int w = 0, h = 0;
                for (AbstractInsnNode in = tick.instructions.getFirst(); in != null; ) {
                    AbstractInsnNode next = in.getNext();
                    if (in instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL && STATUE.equals(mi.owner)) {
                        if ("getTrappedWidth".equals(mi.name) && w == 0) {
                            tick.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, STATUE, "oalgo$scaledTrappedWidth", "(L" + STATUE + ";)F", false));
                            w++;
                        } else if ("getTrappedHeight".equals(mi.name) && h == 0) {
                            tick.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, STATUE, "oalgo$scaledTrappedHeight", "(L" + STATUE + ";)F", false));
                            h++;
                        }
                    }
                    in = next;
                }
                if (w != 1 || h != 1) throw new IllegalStateException("EntityStoneStatue.tick: w=" + w + " h=" + h);
                // Guard CrackAmount: getByteOr -> getIntOr matching putInt
                MethodNode read = findMethod(cn, "readAdditionalSaveData", "(Lnet/minecraft/world/level/storage/ValueInput;)V");
                int crack = 0;
                for (AbstractInsnNode in = read.instructions.getFirst(); in != null; in = in.getNext()) {
                    if (in instanceof MethodInsnNode mi
                            && "net/minecraft/world/level/storage/ValueInput".equals(mi.owner)
                            && "getByteOr".equals(mi.name)
                            && "(Ljava/lang/String;B)B".equals(mi.desc)) {
                        mi.name = "getIntOr";
                        mi.desc = "(Ljava/lang/String;I)I";
                        crack++;
                    }
                }
                if (crack != 1) throw new IllegalStateException("EntityStoneStatue.readAdditionalSaveData: expected 1 getByteOr, got " + crack);
            }
            case CYCLOPS -> {
                int rem = removeAnimCreateFromInit(cn);
                if (rem != 4) throw new IllegalStateException("EntityCyclops.<init>: expected 4 ANIMATION creates, got " + rem);
                initAnimsInClinit(cn, new String[][]{
                    {"ANIMATION_STOMP", "27"},
                    {"ANIMATION_EATPLAYER", "40"},
                    {"ANIMATION_KICK", "20"},
                    {"ANIMATION_ROAR", "30"},
                });
                invertIsAirBranch(findMethod(cn, "aiStep", "()V"), 1);
                rewriteCyclopsBreakBlock(findMethod(cn, "breakBlock", "()V"));
            }
            case CYCLOPS_MELEE -> {
                MethodNode m = findMethod(cn, "checkAndPerformAttack", "(L" + LIVING + ";)V");
                InsnList head = new InsnList();
                LabelNode cont = new LabelNode();
                head.add(new VarInsnNode(Opcodes.ALOAD, 0));
                head.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/entity/ai/goal/MeleeAttackGoal", "mob", "Lnet/minecraft/world/entity/PathfinderMob;"));
                head.add(new TypeInsnNode(Opcodes.INSTANCEOF, CYCLOPS));
                head.add(new JumpInsnNode(Opcodes.IFEQ, cont));
                head.add(new VarInsnNode(Opcodes.ALOAD, 0));
                head.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/entity/ai/goal/MeleeAttackGoal", "mob", "Lnet/minecraft/world/entity/PathfinderMob;"));
                head.add(new TypeInsnNode(Opcodes.CHECKCAST, CYCLOPS));
                head.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CYCLOPS, "getAnimation", "()" + ANIM_DESC, false));
                head.add(new VarInsnNode(Opcodes.ASTORE, 2));
                head.add(new VarInsnNode(Opcodes.ALOAD, 2));
                head.add(new JumpInsnNode(Opcodes.IFNULL, cont));
                head.add(new VarInsnNode(Opcodes.ALOAD, 2));
                head.add(new FieldInsnNode(Opcodes.GETSTATIC, I_ANIMATED, "NO_ANIMATION", ANIM_DESC));
                head.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, cont));
                head.add(new InsnNode(Opcodes.RETURN));
                head.add(cont);
                head.add(fNew(new Object[]{CYCLOPS_MELEE, LIVING}, EMPTY_OBJ));
                m.instructions.insert(head);
            }
            case CYCLOPS_SHEEP -> {
                if (!hasMethod(cn, "canUse", "()Z")) {
                    MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, "canUse", "()Z", null, null);
                    mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
                    mn.instructions.add(new InsnNode(Opcodes.IRETURN));
                    cn.methods.add(mn);
                }
            }
            case SIREN -> {
                MethodNode aiStep = findMethod(cn, "aiStep", "()V");
                int fixed = 0;
                for (AbstractInsnNode in = aiStep.instructions.getFirst(); in != null; in = in.getNext()) {
                    if (in instanceof FieldInsnNode fi
                            && fi.getOpcode() == Opcodes.GETFIELD
                            && VEC3.equals(fi.owner)
                            && "z".equals(fi.name)
                            && "D".equals(fi.desc)) {
                        // First GETFIELD Vec3.z inside ANIMATION_PULL follows Math.signum(this.getX() - attackTarget.getX()) * 0.5D
                        AbstractInsnNode cur = fi.getPrevious();
                        for (int k = 0; k < 14 && cur != null; k++, cur = cur.getPrevious()) {
                            if (cur instanceof MethodInsnNode prevMi && "getX".equals(prevMi.name)) {
                                fi.name = "x";
                                fixed++;
                                break;
                            }
                        }
                        if (fixed > 0) break;
                    }
                }
                if (fixed != 1) throw new IllegalStateException("EntitySiren.aiStep: expected 1 ANIMATION_PULL Vec3.z->x, got " + fixed);
            }
            case SIREN_SWIM -> {
                if (!hasMethod(cn, "oalgo$safeDiv", "(DD)D")) {
                    InsnList il = new InsnList();
                    LabelNode retZero = new LabelNode();
                    il.add(new VarInsnNode(Opcodes.DLOAD, 2));
                    il.add(new LdcInsnNode(1.0e-4d));
                    il.add(new InsnNode(Opcodes.DCMPL));
                    il.add(new JumpInsnNode(Opcodes.IFLE, retZero));
                    il.add(new VarInsnNode(Opcodes.DLOAD, 0));
                    il.add(new VarInsnNode(Opcodes.DLOAD, 2));
                    il.add(new InsnNode(Opcodes.DDIV));
                    il.add(new InsnNode(Opcodes.DRETURN));
                    il.add(retZero);
                    il.add(fNew(new Object[]{Opcodes.DOUBLE, Opcodes.DOUBLE}, EMPTY_OBJ));
                    il.add(new InsnNode(Opcodes.DCONST_0));
                    il.add(new InsnNode(Opcodes.DRETURN));
                    cn.methods.add(makeStatic("oalgo$safeDiv", "(DD)D", il));
                }
                MethodNode tick = findMethod(cn, "tick", "()V");
                int fixed = 0;
                for (AbstractInsnNode in = tick.instructions.getFirst(); in != null; in = in.getNext()) {
                    if (in instanceof MethodInsnNode mi && "java/lang/Math".equals(mi.owner) && "sqrt".equals(mi.name)) {
                        AbstractInsnNode a1 = nextReal(mi); // dstore 9
                        AbstractInsnNode a2 = a1 == null ? null : nextReal(a1); // dload 3
                        AbstractInsnNode a3 = a2 == null ? null : nextReal(a2); // dload 9
                        AbstractInsnNode a4 = a3 == null ? null : nextReal(a3); // ddiv
                        if (a4 != null && a4.getOpcode() == Opcodes.DDIV) {
                            tick.instructions.set(a4, new MethodInsnNode(Opcodes.INVOKESTATIC, SIREN_SWIM, "oalgo$safeDiv", "(DD)D", false));
                            fixed++;
                            break;
                        }
                    }
                }
                if (fixed != 1) throw new IllegalStateException("EntitySiren$SwimmingMoveHelper.tick: expected 1 distanceY/distanceWithY");
            }
            case SIREN_WATER -> {
                MethodNode cu = findMethod(cn, "canUse", "()Z");
                int fixed = 0;
                for (AbstractInsnNode in = cu.instructions.getFirst(); in != null; in = in.getNext()) {
                    if (in instanceof MethodInsnNode mi
                            && "net/minecraft/world/entity/ai/navigation/PathNavigation".equals(mi.owner)
                            && "stop".equals(mi.name)
                            && "()V".equals(mi.desc)) {
                        cu.instructions.set(mi, new InsnNode(Opcodes.POP));
                        fixed++;
                    }
                }
                if (fixed != 1) throw new IllegalStateException("SirenAIFindWaterTarget.canUse: expected 1 nav.stop(), got " + fixed);
            }
            case GHOST -> {
                int rem = removeAnimCreateFromInit(cn);
                if (rem != 2) throw new IllegalStateException("EntityGhost.<init>: expected 2 ANIMATION creates, got " + rem);
                initAnimsInClinit(cn, new String[][]{
                    {"ANIMATION_SCARE", "30"},
                    {"ANIMATION_HIT", "10"},
                });
            }
            case HIPPOGRYPH -> {
                int rem = removeAnimCreateFromInit(cn);
                if (rem != 4) throw new IllegalStateException("EntityHippogryph.<init>: expected 4 ANIMATION creates, got " + rem);
                initAnimsInClinit(cn, new String[][]{
                    {"ANIMATION_EAT", "25"},
                    {"ANIMATION_SPEAK", "15"},
                    {"ANIMATION_SCRATCH", "25"},
                    {"ANIMATION_BITE", "20"},
                });
            }
            case HIPPOCAMPUS -> {
                int rem = removeAnimCreateFromInit(cn);
                if (rem != 1) throw new IllegalStateException("EntityHippocampus.<init>: expected 1 ANIMATION create, got " + rem);
                initAnimsInClinit(cn, new String[][]{
                    {"ANIMATION_SPEAK", "15"},
                });
            }
            default -> throw new IllegalArgumentException("Unexpected class: " + name);
        }
        addMarker(cn);
    }

    private static int replaceDivByFloatWithSafe(MethodNode mn) {
        int count = 0;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; ) {
            AbstractInsnNode nxt = in.getNext();
            if (in.getOpcode() == Opcodes.F2D) {
                AbstractInsnNode ddiv = nextReal(in);
                if (ddiv != null && ddiv.getOpcode() == Opcodes.DDIV) {
                    AbstractInsnNode after = ddiv.getNext();
                    mn.instructions.remove(in);
                    mn.instructions.set(ddiv, new MethodInsnNode(Opcodes.INVOKESTATIC, SEA_SERPENT, "oalgo$safeDiv", "(DF)D", false));
                    count++;
                    in = after;
                    continue;
                }
            }
            in = nxt;
        }
        return count;
    }

    private static void rewriteSeaSerpentPushEntities(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        LabelNode loop = new LabelNode();
        LabelNode next = new LabelNode();
        LabelNode done = new LabelNode();
        InsnList il = mn.instructions;
        // List entities = this.level().getEntities(this, this.getBoundingBox().expandTowards(0.2, 0.0, 0.2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SEA_SERPENT, "level", "()L" + LEVEL + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SEA_SERPENT, "getBoundingBox", "()L" + AABB + ";", false));
        il.add(new LdcInsnNode(0.20000000298023224d));
        il.add(new InsnNode(Opcodes.DCONST_0));
        il.add(new LdcInsnNode(0.20000000298023224d));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AABB, "inflate", "(DDD)L" + AABB + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getEntities", "(L" + ENTITY + ";L" + AABB + ";)Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(loop);
        il.add(fNew(new Object[]{SEA_SERPENT, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, EMPTY_OBJ));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ENTITY));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, PART));
        il.add(new JumpInsnNode(Opcodes.IFNE, next));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "isPushable", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, next));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "push", "(L" + ENTITY + ";)V", false));
        il.add(next);
        il.add(fNew(new Object[]{SEA_SERPENT, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, EMPTY_OBJ));
        il.add(new IincInsnNode(2, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loop));
        il.add(done);
        il.add(fNew(new Object[]{SEA_SERPENT, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, EMPTY_OBJ));
        il.add(new InsnNode(Opcodes.RETURN));
    }

    private static void rewriteSeaSerpentBreakBlock(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        LabelNode ret = new LabelNode();
        LabelNode xLoop = new LabelNode(), yLoop = new LabelNode(), zLoop = new LabelNode();
        LabelNode zNext = new LabelNode(), yNext = new LabelNode(), xNext = new LabelNode();
        LabelNode checkFluid = new LabelNode();
        InsnList il = mn.instructions;
        // if (!IafConfig.seaSerpentGriefing || this.level().isClientSide() || (this.tickCount & 3) != 0) return;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/github/alexthe666/iceandfire/IafConfig", "seaSerpentGriefing", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, ret));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SEA_SERPENT, "level", "()L" + LEVEL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, ret));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SEA_SERPENT, "tickCount", "I"));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new InsnNode(Opcodes.IAND));
        il.add(new JumpInsnNode(Opcodes.IFNE, ret));
        // AABB box = this.getBoundingBox();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SEA_SERPENT, "getBoundingBox", "()L" + AABB + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        // int minX, maxX, minY, maxY, minZ, maxZ
        emitRoundBound(il, 2, "minX", -2, 3);
        emitRoundBound(il, 2, "maxX", +2, 4);
        emitRoundBound(il, 2, "minY", -1, 5);
        emitRoundBound(il, 2, "maxY", +2, 6);
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(pushInt(127));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        emitRoundBound(il, 2, "minZ", -2, 7);
        emitRoundBound(il, 2, "maxZ", +2, 8);
        // MutableBlockPos pos = new MutableBlockPos();
        il.add(new TypeInsnNode(Opcodes.NEW, MUTABLE_POS));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MUTABLE_POS, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        Object[] outerLocals = {SEA_SERPENT, LEVEL, AABB, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MUTABLE_POS, Opcodes.INTEGER};
        Object[] midLocals = {SEA_SERPENT, LEVEL, AABB, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MUTABLE_POS, Opcodes.INTEGER, Opcodes.INTEGER};
        Object[] innerLocals = {SEA_SERPENT, LEVEL, AABB, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MUTABLE_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));
        il.add(xLoop);
        il.add(fNew(outerLocals, EMPTY_OBJ));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, ret));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));
        il.add(yLoop);
        il.add(fNew(midLocals, EMPTY_OBJ));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, xNext));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));
        il.add(zLoop);
        il.add(fNew(innerLocals, EMPTY_OBJ));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, yNext));
        // pos.set(x, y, z); BlockState state = level.getBlockState(pos);
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUTABLE_POS, "set", "(III)L" + MUTABLE_POS + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockState", "(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 13));
        // if (state.isAir()) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "isAir", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, zNext));
        // Block block = state.getBlock(); if (!(block instanceof BushBlock) && !(block instanceof LeavesBlock)) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getBlock", "()Lnet/minecraft/world/level/block/Block;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 14));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/level/block/BushBlock"));
        il.add(new JumpInsnNode(Opcodes.IFNE, checkFluid));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/level/block/LeavesBlock"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, zNext));
        il.add(checkFluid);
        Object[] bodyLocals = {SEA_SERPENT, LEVEL, AABB, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MUTABLE_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, BLOCK_STATE, "net/minecraft/world/level/block/Block"};
        il.add(fNew(bodyLocals, EMPTY_OBJ));
        // if (!level.getFluidState(pos).isEmpty() || state.getShape(level, pos).isEmpty()) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getFluidState", "(L" + BLOCK_POS + ";)Lnet/minecraft/world/level/material/FluidState;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/material/FluidState", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, zNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getShape", "(Lnet/minecraft/world/level/BlockGetter;L" + BLOCK_POS + ";)Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/shapes/VoxelShape", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, zNext));
        // level.destroyBlock(pos.immutable(), true);
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUTABLE_POS, "immutable", "()L" + BLOCK_POS + ";", false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "destroyBlock", "(L" + BLOCK_POS + ";Z)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(zNext);
        il.add(fNew(innerLocals, EMPTY_OBJ));
        il.add(new IincInsnNode(12, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, zLoop));
        il.add(yNext);
        il.add(fNew(midLocals, EMPTY_OBJ));
        il.add(new IincInsnNode(11, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, yLoop));
        il.add(xNext);
        il.add(fNew(outerLocals, EMPTY_OBJ));
        il.add(new IincInsnNode(10, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, xLoop));
        il.add(ret);
        il.add(fNew(new Object[]{SEA_SERPENT}, EMPTY_OBJ));
        il.add(new InsnNode(Opcodes.RETURN));
    }

    private static void rewriteCyclopsBreakBlock(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        LabelNode ret = new LabelNode();
        LabelNode xLoop = new LabelNode(), yLoop = new LabelNode(), zLoop = new LabelNode();
        LabelNode zNext = new LabelNode(), yNext = new LabelNode(), xNext = new LabelNode();
        LabelNode checkShape = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/github/alexthe666/iceandfire/IafConfig", "cyclopsGriefing", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, ret));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CYCLOPS, "level", "()L" + LEVEL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, ret));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CYCLOPS, "tickCount", "I"));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new InsnNode(Opcodes.IAND));
        il.add(new JumpInsnNode(Opcodes.IFNE, ret));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CYCLOPS, "getBoundingBox", "()L" + AABB + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        emitRoundBound(il, 2, "minX", -1, 3);
        emitRoundBound(il, 2, "maxX", +1, 4);
        emitRoundBound(il, 2, "minY", +1, 5);
        emitRoundBound(il, 2, "maxY", +2, 6);
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(pushInt(127));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        emitRoundBound(il, 2, "minZ", -1, 7);
        emitRoundBound(il, 2, "maxZ", +1, 8);
        il.add(new TypeInsnNode(Opcodes.NEW, MUTABLE_POS));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MUTABLE_POS, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        Object[] outerLocals = {CYCLOPS, LEVEL, AABB, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MUTABLE_POS, Opcodes.INTEGER};
        Object[] midLocals = {CYCLOPS, LEVEL, AABB, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MUTABLE_POS, Opcodes.INTEGER, Opcodes.INTEGER};
        Object[] innerLocals = {CYCLOPS, LEVEL, AABB, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MUTABLE_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
        Object[] bodyLocals = {CYCLOPS, LEVEL, AABB, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MUTABLE_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, BLOCK_STATE, "net/minecraft/world/level/block/Block"};
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));
        il.add(xLoop);
        il.add(fNew(outerLocals, EMPTY_OBJ));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, ret));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));
        il.add(yLoop);
        il.add(fNew(midLocals, EMPTY_OBJ));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, xNext));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));
        il.add(zLoop);
        il.add(fNew(innerLocals, EMPTY_OBJ));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, yNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUTABLE_POS, "set", "(III)L" + MUTABLE_POS + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockState", "(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 13));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "isAir", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, zNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getBlock", "()Lnet/minecraft/world/level/block/Block;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 14));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/level/block/BushBlock"));
        il.add(new JumpInsnNode(Opcodes.IFNE, zNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/Blocks", "BEDROCK", "Lnet/minecraft/world/level/block/Block;"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, zNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/level/block/LeavesBlock"));
        il.add(new JumpInsnNode(Opcodes.IFNE, checkShape));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/tags/BlockTags", "LOGS", "Lnet/minecraft/tags/TagKey;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "is", "(Lnet/minecraft/tags/TagKey;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, zNext));
        il.add(checkShape);
        il.add(fNew(bodyLocals, EMPTY_OBJ));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getShape", "(Lnet/minecraft/world/level/BlockGetter;L" + BLOCK_POS + ";)Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/shapes/VoxelShape", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, zNext));
        il.add(new TypeInsnNode(Opcodes.NEW, "com/github/alexthe666/iceandfire/api/event/GenericGriefEvent"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/github/alexthe666/iceandfire/api/event/GenericGriefEvent", "<init>", "(L" + LIVING + ";DDD)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "dev/vladeezyy/iceandfire/bus/IafBus", "post", "(Ldev/vladeezyy/iceandfire/bus/Event;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, zNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUTABLE_POS, "immutable", "()L" + BLOCK_POS + ";", false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "destroyBlock", "(L" + BLOCK_POS + ";Z)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(zNext);
        il.add(fNew(innerLocals, EMPTY_OBJ));
        il.add(new IincInsnNode(12, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, zLoop));
        il.add(yNext);
        il.add(fNew(midLocals, EMPTY_OBJ));
        il.add(new IincInsnNode(11, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, yLoop));
        il.add(xNext);
        il.add(fNew(outerLocals, EMPTY_OBJ));
        il.add(new IincInsnNode(10, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, xLoop));
        il.add(ret);
        il.add(fNew(new Object[]{CYCLOPS}, EMPTY_OBJ));
        il.add(new InsnNode(Opcodes.RETURN));
    }

    private static void emitRoundBound(InsnList il, int boxSlot, String field, int delta, int dstSlot) {
        il.add(new VarInsnNode(Opcodes.ALOAD, boxSlot));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, field, "D"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "round", "(D)J", false));
        il.add(new InsnNode(Opcodes.L2I));
        if (delta != 0) {
            il.add(pushInt(delta));
            il.add(new InsnNode(Opcodes.IADD));
        }
        il.add(new VarInsnNode(Opcodes.ISTORE, dstSlot));
    }

    private static void verifyBytes(byte[] bytes, String label) throws Exception {
        ClassNode vn = new ClassNode();
        new ClassReader(bytes).accept(vn, ClassReader.EXPAND_FRAMES);
        // 1) BasicVerifier over every method (no external classloading required)
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : vn.methods) {
            analyzer.analyze(vn.name, mn);
        }
        // 2) CheckClassAdapter structural & frame verification (data-flow checked by BasicVerifier above + real JVM -Xverify:all)
        new ClassReader(bytes).accept(new CheckClassAdapter(new ClassWriter(0), false), ClassReader.EXPAND_FRAMES);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Path.of(args[1]);
        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        if ("check".equals(mode)) {
            if (!hasField(cn, MARKER)) {
                System.exit(1);
            }
            verifyBytes(raw, cn.name);
            System.exit(0);
        }
        Path outPath = Path.of(args[2]);
        if (hasField(cn, MARKER)) {
            verifyBytes(raw, cn.name);
            Files.write(outPath, raw);
            System.exit(0);
        }
        patchClass(cn);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyBytes(out, cn.name);
        Files.write(outPath, out);
    }
}
"""

VERIFY_JAVA = r"""
import java.io.*;
import java.net.*;
import java.nio.file.*;
import java.util.*;

public class RealJvmVerifier {
    public static void main(String[] args) throws Exception {
        Path jar = Path.of(args[0]);
        List<URL> urls = new ArrayList<>();
        urls.add(jar.toUri().toURL());
        for (int i = 1; i < args.length; i++) {
            Path p = Path.of(args[i]);
            if (Files.isDirectory(p)) {
                try (var stream = Files.walk(p)) {
                    stream.filter(f -> f.toString().endsWith(".jar")).forEach(f -> {
                        try { urls.add(f.toUri().toURL()); } catch (Exception ignored) {}
                    });
                }
            } else if (Files.exists(p)) {
                urls.add(p.toUri().toURL());
            }
        }
        // Verify with Class.forName(name, false, loader) under -Xverify:all (no <clinit> run needed, forces full bytecode verify on link? force getDeclaredMethods() too!)
        String[] classes = {
            "com.github.alexthe666.iceandfire.entity.EntityDragonBase",
            "com.github.alexthe666.iceandfire.entity.EntityFireDragon",
            "com.github.alexthe666.iceandfire.entity.EntityIceDragon",
            "com.github.alexthe666.iceandfire.entity.EntityLightningDragon",
            "com.github.alexthe666.iceandfire.entity.IafDragonLogic",
            "com.github.alexthe666.iceandfire.entity.IafDragonFlightManager$FlightMoveHelper",
            "com.github.alexthe666.iceandfire.entity.IafDragonFlightManager$PlayerFlightMoveHelper",
            "com.github.alexthe666.iceandfire.entity.util.DragonUtils",
            "com.github.alexthe666.iceandfire.entity.ai.DragonAIMate",
            "com.github.alexthe666.iceandfire.pathfinding.raycoms.AdvancedPathNavigate",
            "com.github.alexthe666.iceandfire.entity.EntitySeaSerpent",
            "com.github.alexthe666.iceandfire.entity.ai.SeaSerpentAIMeleeJump",
            "com.github.alexthe666.iceandfire.entity.ai.SeaSerpentAIAttackMelee",
            "com.github.alexthe666.iceandfire.entity.EntityGorgon",
            "com.github.alexthe666.iceandfire.entity.EntityStoneStatue",
            "com.github.alexthe666.iceandfire.entity.EntityCyclops",
            "com.github.alexthe666.iceandfire.entity.ai.CyclopsAIAttackMelee",
            "com.github.alexthe666.iceandfire.entity.ai.CyclopsAITargetSheepPlayers",
            "com.github.alexthe666.iceandfire.entity.EntitySiren",
            "com.github.alexthe666.iceandfire.entity.EntitySiren$SwimmingMoveHelper",
            "com.github.alexthe666.iceandfire.entity.ai.SirenAIFindWaterTarget",
            "com.github.alexthe666.iceandfire.entity.EntityGhost",
            "com.github.alexthe666.iceandfire.entity.EntityHippogryph",
            "com.github.alexthe666.iceandfire.entity.EntityHippocampus"
        };
        int ok = 0;
        try (URLClassLoader loader = new URLClassLoader(urls.toArray(new URL[0]), RealJvmVerifier.class.getClassLoader())) {
            for (String c : classes) {
                Class<?> cls = Class.forName(c, false, loader);
                cls.getDeclaredMethods();
                cls.getDeclaredConstructors();
                cls.getDeclaredField("oalgo$mobAiFixed");
                ok++;
            }
        }
        System.out.println("JVM_VERIFY_OK=" + ok + "/" + classes.length);
    }
}
"""


def _compile_patcher(work: Path, asm_cp: str) -> str:
    javac = find_java_tool("javac")
    p_java = work / "IceAndFireMobAiPatcher.java"
    p_java.write_text(PATCHER_JAVA.lstrip(), encoding="utf-8")
    subprocess.run([javac, "-cp", asm_cp, "-d", str(work), str(p_java)], check=True)
    return f"{work}{os.pathsep}{asm_cp}"


def check_or_apply(jar_path: Path, apply_mode: bool) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        missing = [e for e in TARGETS if e not in names]
        if missing:
            print(f"ERROR: Not an IceAndFire-Suite JAR; missing: {missing}", file=sys.stderr)
            return 2

    java = find_java_tool("java")
    asm_cp = find_asm_classpath()

    with tempfile.TemporaryDirectory(prefix="oalgo_iaf_mobai_") as td:
        work = Path(td)
        cp = _compile_patcher(work, asm_cp)

        extracted: list[tuple[str, Path]] = []
        with zipfile.ZipFile(jar_path, "r") as zf:
            for idx, entry in enumerate(TARGETS):
                p = work / f"in_{idx}.class"
                p.write_bytes(zf.read(entry))
                extracted.append((entry, p))

        all_ok = True
        for entry, p in extracted:
            r = subprocess.run([java, "-cp", cp, "IceAndFireMobAiPatcher", "check", str(p)], capture_output=True, text=True)
            if r.returncode != 0:
                all_ok = False
                if not apply_mode and r.stderr.strip():
                    sys.stderr.write(f"CHECK FAIL {entry}: {r.stderr.strip()}\n")

        if not apply_mode:
            print("PATCHED" if all_ok else "UNPATCHED")
            return 0 if all_ok else 1

        if all_ok:
            print("ALREADY_PATCHED")
            return 0

        patched: dict[str, bytes] = {}
        for idx, (entry, p) in enumerate(extracted):
            out_p = work / f"out_{idx}.class"
            r = subprocess.run([java, "-cp", cp, "IceAndFireMobAiPatcher", "apply", str(p), str(out_p)], capture_output=True, text=True)
            if r.returncode != 0:
                sys.stderr.write(f"APPLY FAIL {entry}:\n{r.stdout}{r.stderr}\n")
                return 2
            patched[entry] = out_p.read_bytes()

        tmp_jar = jar_path.with_name(jar_path.name + ".tmp")
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
            for info in zin.infolist():
                data = patched.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                new_info = zipfile.ZipInfo(info.filename, date_time=(2026, 1, 1, 0, 0, 0))
                is_jij = info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")
                new_info.compress_type = zipfile.ZIP_STORED if (is_jij or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
                new_info.external_attr = info.external_attr
                zout.writestr(new_info, data)
        verify_zip_integrity(tmp_jar)
        os.replace(tmp_jar, jar_path)
        print(f"APPLIED ({len(patched)} classes)")
        return 0


def run_self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="oalgo_iaf_mobai_test_") as td:
        work = Path(td)
        a = work / "a.jar"
        b = work / "b.jar"
        bad = work / "bad.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        with zipfile.ZipFile(bad, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", b"Manifest-Version: 1.0\n")

        # 1) Negative test: unrelated JAR must fail cleanly with rc=2
        neg_rc = check_or_apply(bad, apply_mode=False)
        neg_ok = neg_rc == 2

        # 2) Apply twice on a.jar (idempotency)
        r1 = check_or_apply(a, apply_mode=True)
        h1 = sha256_file(a)
        c1 = check_or_apply(a, apply_mode=False)
        r2 = check_or_apply(a, apply_mode=True)
        h2 = sha256_file(a)
        idem_ok = (r1 == 0 and c1 == 0 and r2 == 0 and h1 == h2)
        if not idem_ok:
            print(f"IDEM=False DET=False NEG={neg_ok} JVM=False (r1={r1} c1={c1} r2={r2})")
            return 1

        # 3) Apply on fresh copy b.jar (determinism)
        rb = check_or_apply(b, apply_mode=True)
        hb = sha256_file(b)
        det_ok = (rb == 0 and hb == h1)

        # 4) Real JVM -Xverify:all against MC 26.4 server libraries if present
        libs_dir = Path(r"C:\oalgocraft\_build\porter-test-server\libraries")
        jvm_ok = True
        if libs_dir.is_dir():
            javac = find_java_tool("javac")
            java = find_java_tool("java")
            vj = work / "RealJvmVerifier.java"
            vj.write_text(VERIFY_JAVA.lstrip(), encoding="utf-8")
            subprocess.run([javac, "-d", str(work), str(vj)], check=True)
            vr = subprocess.run([java, "-Xverify:all", "-cp", str(work), "RealJvmVerifier", str(a), str(libs_dir)], capture_output=True, text=True)
            print(vr.stdout.strip())
            if vr.returncode != 0:
                sys.stderr.write(vr.stderr)
                jvm_ok = False
        else:
            print("JVM_VERIFY_SKIPPED (no porter-test-server libraries)")

        print(f"IDEM={idem_ok} DET={det_ok} NEG={neg_ok} JVM={jvm_ok} SHA256={h1.upper()}")
        return 0 if (idem_ok and det_ok and neg_ok and jvm_ok) else 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    p.add_argument("jar", type=Path)
    ns = p.parse_args(argv)
    if ns.self_test:
        return run_self_test(ns.jar)
    return check_or_apply(ns.jar, apply_mode=ns.apply)


if __name__ == "__main__":
    sys.exit(main())
