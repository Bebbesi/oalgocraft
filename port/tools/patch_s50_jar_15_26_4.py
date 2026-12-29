#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + JSON patcher for Slice JAR-15
(Mobs & Fauna — MC 26.4 / Java 25 LTS).

Targets 6 JARs in slice JAR-15 (Aquaculture-26.4-2.10.2.jar audited clean no-op):

  1. Ecologics-NeoFab-26.4-2.8.1.jar:
     - P0 crash: PotBlockEntity#clearContent()V calls NonNullList.clear() on a fixed-size
       NonNullList.withSize(9, ItemStack.EMPTY) -> replace with Collections.fill(..., EMPTY).
     - Java 25 opt: Squirrel$Variant#getSpawnVariant eliminates Arrays.stream().filter().toArray()
       using lazy-cached static common/rare arrays.
     - Mixin compat: ecologics-common.mixins.json JAVA_21 -> JAVA_25.
     - Asset fix (A5-J14): assets/ecologics/models/coaster/maple_pancake.json points
       "pancake" to existing ecologics:block/maple_pancakes_pancake.

  2. friendsandfoes-neoforge-5.0.7+mc26.4.jar:
     - P1 sync chunk-load bug: BarnacleLocateHidingSpotTask#findHidingSpots scans 18,513 blocks
       calling BarnacleEntity.isHidingSpot without ServerLevel.hasChunk(x >> 4, z >> 4).
       Guard via oalgo$isLoadedHidingSpot(ServerLevel, BlockPos) (zero new branches in caller).

  3. naturalist-neoforge-26.4-2.0.7.jar:
     - P1 attribute sync spam: Rhino#aiStep()V calls MOVEMENT_SPEED.setBaseValue(...) every tick
       even when unchanged -> guard via oalgo$setBaseValueIfChanged(AttributeInstance, double).
     - Java 25 opt: MobVariantUtil#selectVariantForSpawn replaces 2 Stream pipelines + 5 lambdas
       + Boolean boxing with a single-pass indexed Registry.get(int) loop.

  4. mowziesmobs-26.4-1.8.2.jar:
     - P1 broken worldgen pool: prune 2 missing NBT entries (monastery_wall_straight_deadend,
       monastery_wall_corner_deadend) from monastery/dead_end_connect_pool.json.
     - P2 server ClientOnly safety (A3-17): guard EntityGeomancyBase#spawnExplosionParticles()V
       and EntityPillar#spawnExplosionParticles()V with if (!this.level().isClientSide()) return;.
     - Java 25 opt: MowzieEntity#getAttackableEntityLivingBaseNearby replaces
       Stream.filter().map().collect(Collectors.toList()) with an indexed ArrayList loop.

  5. Abnormals-Suite-26.4.jar:
     - P1 live chunkgen log spam (T2-11): Blueprint EntityMixin#lambda$read$0 logs
       "Received NBT for unknown Tracked Data: {}" on every legacy entity load -> deduplicate
       once-per-key via TrackedDataManager.oalgo$logUnknownTrackedDataOnce (ConcurrentHashMap key set).
     - P1 spawn hotspot (A4-J15): Upgrade Aquatic Pike#checkPikeSpawnRules checks
       WaterAnimal.checkSurfaceWaterAnimalSpawnRules first, then replaces 810-block
       BlockPos.betweenClosedStream().filter().toList().size() with a zero-alloc MutableBlockPos
       loop with per-column hasChunk guard and early exit once roll < 0.05f * count.
     - Mixin compat (T2-11): autumnity/blueprint/buzzier_bees.mixins.json JAVA_21 -> JAVA_25.
     - Asset fix (A5-J14): assets/atmospheric/models/block/passion_vine.json fixes texture typo
       atmospheric:block/passion_vine_stage_1 -> atmospheric:block/passion_vine_stage1.

  6. arphex-26.4.jar:
     - P0 GL=0/0/0/0/0 & boot opt: remove dead pre-Vulkan OpenGL mixin IrisSodiumTerrainTextureMixin
       and its IMixinConfigPlugin GeckoIrisMixinGate from arphex.gecko_pet_death_messages.mixins.json
       and the JAR (keeps GeckoPetDeathMessagesMixin, VelocityInterferenceMixin, RiderJumpInputAccessor).
     - P1 126x entity-tick fast-exit: EntityAnimationFactory#onEntityTick(EntityTickEvent$Pre)
       fast-exits via "net.arphex.entity".equals(entity.getClass().getPackageName()), bypassing
       126 sequential instanceof checks on every non-Arphex entity every tick.
     - P1 7 dead/pure-scale @EventBusSubscriber EntityTickEvent$Pre listeners: strip
       @EventBusSubscriber/@SubscribeEvent from AnimationTransferProcedure, ClimbingProcedure,
       RushScareSolidBoundingBoxConditionProcedure, SpiderMothDwellerBoundingBoxScaleProcedure,
       BloodWormEntityVisualScaleProcedure, ScorpioidBloodlusterEntityVisualScaleProcedure,
       SpiderMothDwellerEntityVisualScaleProcedure (preserving execute() for direct callers).
     - P1 per-frame render gate: gate RenderTest7Procedure#extractShapes behind
       ExtraProceduresSupport.oalgo$hasArphexActivity(event) || laser_emitter_near > 0.
     - P1 42-dim tick waste: ArphexModVariables#onWorldTick only polls WorldVariables when
       !serverLevel.players().isEmpty() and only polls MapVariables on Level.OVERWORLD.
     - P1 232x Stream-sort elimination (A4-J15): rewrite all 232 exact
       list.stream().sorted(Comparator.comparingDouble(fn)).toList() sites to
       ExtraProceduresSupport.oalgo$sortByDist(List, ToDoubleFunction) (zero alloc for size <= 1).
     - P1 35x unguarded setBaseValue guard: rewrite all 35 unguarded AttributeInstance.setBaseValue
       sites in Arphex tick procedures to ExtraProceduresSupport.oalgo$setBaseValueIfChanged.
     - P1 1,168x constant Identifier hoisting (A4-J15): hoist strictly-adjacent constant
       Identifier.parse / tryParse / fromNamespaceAndPath calls into lazy per-class static caches.

Hard invariants:
  - Strictly ClassWriter(ClassWriter.COMPUTE_MAXS) ONLY (never COMPUTE_FRAMES).
  - Explicit F_FULL / F_SAME FrameNodes on every injected branch/loop.
  - CheckClassAdapter + BasicVerifier + binary duplicate (name, desc) check on every modified class.
  - Signatures (.SF/.RSA/.DSA/.EC) stripped when modified; ZIP_STORED preserved for META-INF/jarjar/*.jar.
  - Exit codes: 0 = clean/applied, 1 = pending (--check), 2 = error.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
    write_zip_entry,
)

JAR_ECOLOGICS = "Ecologics-NeoFab-26.4-2.8.1.jar"
JAR_FF = "friendsandfoes-neoforge-5.0.7+mc26.4.jar"
JAR_NATURALIST = "naturalist-neoforge-26.4-2.0.7.jar"
JAR_MOWZIE = "mowziesmobs-26.4-1.8.2.jar"
JAR_ABNORMALS = "Abnormals-Suite-26.4.jar"
JAR_ARPHEX = "arphex-26.4.jar"

ALL_JARS = [
    JAR_ECOLOGICS,
    JAR_FF,
    JAR_NATURALIST,
    JAR_MOWZIE,
    JAR_ABNORMALS,
    JAR_ARPHEX,
]

JAVA_TRANSFORMER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchS50Jar15 {

    static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name) && (desc == null || f.desc.equals(desc))) return true;
        }
        return false;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && (desc == null || m.desc.equals(desc))) return true;
        }
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && (desc == null || m.desc.equals(desc))) return m;
        }
        return null;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    static boolean isMixinOrInterface(ClassNode cn) {
        if ((cn.access & (Opcodes.ACC_INTERFACE | Opcodes.ACC_ANNOTATION)) != 0) return true;
        if (cn.invisibleAnnotations != null) {
            for (AnnotationNode a : cn.invisibleAnnotations) {
                if (a.desc != null && a.desc.contains("org/spongepowered/asm/mixin/Mixin")) return true;
            }
        }
        if (cn.visibleAnnotations != null) {
            for (AnnotationNode a : cn.visibleAnnotations) {
                if (a.desc != null && a.desc.contains("org/spongepowered/asm/mixin/Mixin")) return true;
            }
        }
        return false;
    }

    static void checkNoDuplicateMembers(ClassNode cn, String label) {
        Set<String> fkeys = new HashSet<>();
        for (FieldNode f : cn.fields) {
            if (!fkeys.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field in " + label + ": " + f.name + ":" + f.desc);
            }
        }
        Set<String> mkeys = new HashSet<>();
        for (MethodNode m : cn.methods) {
            if (!mkeys.add(m.name + m.desc)) {
                throw new IllegalStateException("Duplicate method in " + label + ": " + m.name + m.desc);
            }
        }
    }

    static byte[] writeAndVerify(ClassNode cn, String label) {
        checkNoDuplicateMembers(cn, label);
        // HARD INVARIANT: COMPUTE_MAXS ONLY — never COMPUTE_FRAMES!
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), 0);
        checkNoDuplicateMembers(vcn, label);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : vcn.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            if (m.instructions == null || m.instructions.size() == 0) continue;
            try {
                analyzer.analyze(vcn.name, m);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException("BasicVerifier failed on " + label + "#" + m.name + m.desc + ": " + ex.getMessage(), ex);
            }
        }
        return out;
    }

    static ClassNode readRaw(byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, 0);
        return cn;
    }

    static void addSetBaseValueHelper(ClassNode cn, int access) {
        if (hasMethod(cn, "oalgo$setBaseValueIfChanged", "(Lnet/minecraft/world/entity/ai/attributes/AttributeInstance;D)V")) return;
        MethodNode m = new MethodNode(
            access | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$setBaseValueIfChanged",
            "(Lnet/minecraft/world/entity/ai/attributes/AttributeInstance;D)V",
            null,
            null
        );
        InsnList il = m.instructions;
        LabelNode lRet = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/ai/attributes/AttributeInstance", "getBaseValue", "()D", false));
        il.add(new VarInsnNode(Opcodes.DLOAD, 1));
        il.add(new InsnNode(Opcodes.DCMPL));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.DLOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/ai/attributes/AttributeInstance", "setBaseValue", "(D)V", false));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 2,
            new Object[]{"net/minecraft/world/entity/ai/attributes/AttributeInstance", Opcodes.DOUBLE},
            0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(m);
    }

    // ==================== 1. ECOLOGICS ====================
    static void processEcologics(Path jarPath, boolean checkOnly, Path outDir) throws Exception {
        int pending = 0;
        Map<String, byte[]> replacements = new LinkedHashMap<>();

        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            // 1a. PotBlockEntity.clearContent
            String potCls = "samebutdifferent/ecologics/block/entity/PotBlockEntity.class";
            byte[] rawPot = readEntry(zf, potCls);
            ClassNode cnPot = readRaw(rawPot);
            MethodNode mClear = findMethod(cnPot, "clearContent", "()V");
            if (mClear == null) throw new IllegalStateException("Missing PotBlockEntity.clearContent");
            boolean potPending = false;
            for (AbstractInsnNode n : mClear.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals("net/minecraft/core/NonNullList") && mi.name.equals("clear") && mi.desc.equals("()V")) {
                    potPending = true;
                    if (!checkOnly) {
                        InsnList rep = new InsnList();
                        rep.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/ItemStack", "EMPTY", "Lnet/minecraft/world/item/ItemStack;"));
                        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "fill", "(Ljava/util/List;Ljava/lang/Object;)V", false));
                        mClear.instructions.insertBefore(mi, rep);
                        mClear.instructions.remove(mi);
                    }
                }
            }
            if (potPending) {
                pending++;
                if (!checkOnly) replacements.put(potCls, writeAndVerify(cnPot, potCls));
            }

            // 1b. Squirrel$Variant.getSpawnVariant
            String sqCls = "samebutdifferent/ecologics/entity/Squirrel$Variant.class";
            byte[] rawSq = readEntry(zf, sqCls);
            ClassNode cnSq = readRaw(rawSq);
            if (!hasMethod(cnSq, "oalgo$pool", "(Z)[Lsamebutdifferent/ecologics/entity/Squirrel$Variant;")) {
                pending++;
                if (!checkOnly) {
                    String varType = "samebutdifferent/ecologics/entity/Squirrel$Variant";
                    String arrDesc = "[L" + varType + ";";
                    if (!hasField(cnSq, "oalgo$commonVariants", arrDesc)) {
                        cnSq.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC, "oalgo$commonVariants", arrDesc, null, null));
                    }
                    if (!hasField(cnSq, "oalgo$rareVariants", arrDesc)) {
                        cnSq.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC, "oalgo$rareVariants", arrDesc, null, null));
                    }

                    MethodNode mPool = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$pool", "(Z)" + arrDesc, null, null);
                    InsnList il = mPool.instructions;
                    LabelNode lRare = new LabelNode();
                    LabelNode lGot = new LabelNode();
                    LabelNode lBuild = new LabelNode();
                    LabelNode lLoop1 = new LabelNode();
                    LabelNode lLoop1Inc = new LabelNode();
                    LabelNode lLoop1End = new LabelNode();
                    LabelNode lLoop2 = new LabelNode();
                    LabelNode lLoop2Inc = new LabelNode();
                    LabelNode lLoop2End = new LabelNode();
                    LabelNode lStoreRare = new LabelNode();
                    LabelNode lDone = new LabelNode();

                    // res = common ? oalgo$commonVariants : oalgo$rareVariants
                    il.add(new VarInsnNode(Opcodes.ILOAD, 0));
                    il.add(new JumpInsnNode(Opcodes.IFEQ, lRare));
                    il.add(new FieldInsnNode(Opcodes.GETSTATIC, varType, "oalgo$commonVariants", arrDesc));
                    il.add(new JumpInsnNode(Opcodes.GOTO, lGot));
                    il.add(lRare);
                    il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{Opcodes.INTEGER}, 0, new Object[]{}));
                    il.add(new FieldInsnNode(Opcodes.GETSTATIC, varType, "oalgo$rareVariants", arrDesc));
                    il.add(lGot);
                    il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{Opcodes.INTEGER}, 1, new Object[]{arrDesc}));
                    il.add(new VarInsnNode(Opcodes.ASTORE, 1));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    il.add(new JumpInsnNode(Opcodes.IFNULL, lBuild));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    il.add(new InsnNode(Opcodes.ARETURN));

                    // Build pool from values()
                    il.add(lBuild);
                    il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{Opcodes.INTEGER, arrDesc}, 0, new Object[]{}));
                    il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, varType, "values", "()" + arrDesc, false));
                    il.add(new VarInsnNode(Opcodes.ASTORE, 2)); // all
                    il.add(new InsnNode(Opcodes.ICONST_0));
                    il.add(new VarInsnNode(Opcodes.ISTORE, 3)); // count
                    il.add(new InsnNode(Opcodes.ICONST_0));
                    il.add(new VarInsnNode(Opcodes.ISTORE, 4)); // i
                    il.add(lLoop1);
                    il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{Opcodes.INTEGER, arrDesc, arrDesc, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
                    il.add(new VarInsnNode(Opcodes.ILOAD, 4));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    il.add(new InsnNode(Opcodes.ARRAYLENGTH));
                    il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lLoop1End));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    il.add(new VarInsnNode(Opcodes.ILOAD, 4));
                    il.add(new InsnNode(Opcodes.AALOAD));
                    il.add(new FieldInsnNode(Opcodes.GETFIELD, varType, "common", "Z"));
                    il.add(new VarInsnNode(Opcodes.ILOAD, 0));
                    il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lLoop1Inc));
                    il.add(new IincInsnNode(3, 1));
                    il.add(lLoop1Inc);
                    il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{Opcodes.INTEGER, arrDesc, arrDesc, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
                    il.add(new IincInsnNode(4, 1));
                    il.add(new JumpInsnNode(Opcodes.GOTO, lLoop1));

                    il.add(lLoop1End);
                    il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{Opcodes.INTEGER, arrDesc, arrDesc, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
                    il.add(new VarInsnNode(Opcodes.ILOAD, 3));
                    il.add(new TypeInsnNode(Opcodes.ANEWARRAY, varType));
                    il.add(new VarInsnNode(Opcodes.ASTORE, 1)); // out
                    il.add(new InsnNode(Opcodes.ICONST_0));
                    il.add(new VarInsnNode(Opcodes.ISTORE, 5)); // idx
                    il.add(new InsnNode(Opcodes.ICONST_0));
                    il.add(new VarInsnNode(Opcodes.ISTORE, 4)); // i = 0
                    il.add(lLoop2);
                    il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{Opcodes.INTEGER, arrDesc, arrDesc, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
                    il.add(new VarInsnNode(Opcodes.ILOAD, 4));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    il.add(new InsnNode(Opcodes.ARRAYLENGTH));
                    il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lLoop2End));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    il.add(new VarInsnNode(Opcodes.ILOAD, 4));
                    il.add(new InsnNode(Opcodes.AALOAD));
                    il.add(new VarInsnNode(Opcodes.ASTORE, 6));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 6));
                    il.add(new FieldInsnNode(Opcodes.GETFIELD, varType, "common", "Z"));
                    il.add(new VarInsnNode(Opcodes.ILOAD, 0));
                    il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lLoop2Inc));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    il.add(new VarInsnNode(Opcodes.ILOAD, 5));
                    il.add(new IincInsnNode(5, 1));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 6));
                    il.add(new InsnNode(Opcodes.AASTORE));
                    il.add(lLoop2Inc);
                    il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{Opcodes.INTEGER, arrDesc, arrDesc, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
                    il.add(new IincInsnNode(4, 1));
                    il.add(new JumpInsnNode(Opcodes.GOTO, lLoop2));

                    il.add(lLoop2End);
                    il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{Opcodes.INTEGER, arrDesc, arrDesc, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
                    il.add(new VarInsnNode(Opcodes.ILOAD, 0));
                    il.add(new JumpInsnNode(Opcodes.IFEQ, lStoreRare));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    il.add(new FieldInsnNode(Opcodes.PUTSTATIC, varType, "oalgo$commonVariants", arrDesc));
                    il.add(new JumpInsnNode(Opcodes.GOTO, lDone));
                    il.add(lStoreRare);
                    il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{Opcodes.INTEGER, arrDesc, arrDesc, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    il.add(new FieldInsnNode(Opcodes.PUTSTATIC, varType, "oalgo$rareVariants", arrDesc));
                    il.add(lDone);
                    il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{Opcodes.INTEGER, arrDesc, arrDesc, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    il.add(new InsnNode(Opcodes.ARETURN));
                    cnSq.methods.add(mPool);

                    MethodNode mGet = findMethod(cnSq, "getSpawnVariant", "(Lnet/minecraft/util/RandomSource;Z)Lsamebutdifferent/ecologics/entity/Squirrel$Variant;");
                    if (mGet == null) throw new IllegalStateException("Missing Squirrel$Variant.getSpawnVariant");
                    mGet.instructions.clear();
                    mGet.tryCatchBlocks.clear();
                    mGet.localVariables = null;
                    mGet.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
                    mGet.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, varType, "oalgo$pool", "(Z)" + arrDesc, false));
                    mGet.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    mGet.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Util", "getRandom", "([Ljava/lang/Object;Lnet/minecraft/util/RandomSource;)Ljava/lang/Object;", false));
                    mGet.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, varType));
                    mGet.instructions.add(new InsnNode(Opcodes.ARETURN));

                    replacements.put(sqCls, writeAndVerify(cnSq, sqCls));
                }
            }
        }
        emitResult("ecologics", pending, replacements, outDir);
    }

    // ==================== 2. FRIENDS AND FOES ====================
    static void processFriendsAndFoes(Path jarPath, boolean checkOnly, Path outDir) throws Exception {
        int pending = 0;
        Map<String, byte[]> replacements = new LinkedHashMap<>();
        String taskCls = "com/faboslav/friendsandfoes/common/entity/ai/brain/task/barnacle/BarnacleLocateHidingSpotTask.class";
        String taskInt = "com/faboslav/friendsandfoes/common/entity/ai/brain/task/barnacle/BarnacleLocateHidingSpotTask";

        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            byte[] raw = readEntry(zf, taskCls);
            ClassNode cn = readRaw(raw);
            MethodNode mFind = findMethod(cn, "findHidingSpots", "(Lnet/minecraft/server/level/ServerLevel;Lcom/faboslav/friendsandfoes/common/entity/BarnacleEntity;)Ljava/util/List;");
            if (mFind == null) throw new IllegalStateException("Missing BarnacleLocateHidingSpotTask.findHidingSpots");
            boolean needs = false;
            for (AbstractInsnNode n : mFind.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals("com/faboslav/friendsandfoes/common/entity/BarnacleEntity")
                    && mi.name.equals("isHidingSpot")
                    && mi.desc.equals("(Lnet/minecraft/world/level/LevelReader;Lnet/minecraft/core/BlockPos;)Z")) {
                    needs = true;
                    if (!checkOnly) {
                        mi.owner = taskInt;
                        mi.name = "oalgo$isLoadedHidingSpot";
                        mi.desc = "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;)Z";
                    }
                }
            }
            if (needs) {
                pending++;
                if (!checkOnly) {
                    if (!hasMethod(cn, "oalgo$isLoadedHidingSpot", "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;)Z")) {
                        MethodNode helper = new MethodNode(
                            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                            "oalgo$isLoadedHidingSpot",
                            "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;)Z",
                            null, null
                        );
                        InsnList il = helper.instructions;
                        LabelNode lOk = new LabelNode();
                        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
                        il.add(new InsnNode(Opcodes.ICONST_4));
                        il.add(new InsnNode(Opcodes.ISHR));
                        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
                        il.add(new InsnNode(Opcodes.ICONST_4));
                        il.add(new InsnNode(Opcodes.ISHR));
                        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "hasChunk", "(II)Z", false));
                        il.add(new JumpInsnNode(Opcodes.IFNE, lOk));
                        il.add(new InsnNode(Opcodes.ICONST_0));
                        il.add(new InsnNode(Opcodes.IRETURN));
                        il.add(lOk);
                        il.add(new FrameNode(Opcodes.F_FULL, 2,
                            new Object[]{"net/minecraft/server/level/ServerLevel", "net/minecraft/core/BlockPos"},
                            0, new Object[]{}));
                        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/faboslav/friendsandfoes/common/entity/BarnacleEntity", "isHidingSpot", "(Lnet/minecraft/world/level/LevelReader;Lnet/minecraft/core/BlockPos;)Z", false));
                        il.add(new InsnNode(Opcodes.IRETURN));
                        cn.methods.add(helper);
                    }
                    replacements.put(taskCls, writeAndVerify(cn, taskCls));
                }
            }
        }
        emitResult("friendsandfoes", pending, replacements, outDir);
    }

    // ==================== 3. NATURALIST ====================
    static void processNaturalist(Path jarPath, boolean checkOnly, Path outDir) throws Exception {
        int pending = 0;
        Map<String, byte[]> replacements = new LinkedHashMap<>();

        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            // 3a. Rhino.aiStep setBaseValue guard
            String rhinoCls = "com/crispytwig/naturalist/world/entity/animal/rhino/Rhino.class";
            String rhinoInt = "com/crispytwig/naturalist/world/entity/animal/rhino/Rhino";
            ClassNode cnRhino = readRaw(readEntry(zf, rhinoCls));
            MethodNode mAi = findMethod(cnRhino, "aiStep", "()V");
            if (mAi == null) throw new IllegalStateException("Missing Rhino.aiStep");
            boolean rhinoNeeds = false;
            for (AbstractInsnNode n : mAi.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals("net/minecraft/world/entity/ai/attributes/AttributeInstance")
                    && mi.name.equals("setBaseValue") && mi.desc.equals("(D)V")) {
                    rhinoNeeds = true;
                    if (!checkOnly) {
                        mi.setOpcode(Opcodes.INVOKESTATIC);
                        mi.owner = rhinoInt;
                        mi.name = "oalgo$setBaseValueIfChanged";
                        mi.desc = "(Lnet/minecraft/world/entity/ai/attributes/AttributeInstance;D)V";
                        mi.itf = false;
                    }
                }
            }
            if (rhinoNeeds) {
                pending++;
                if (!checkOnly) {
                    addSetBaseValueHelper(cnRhino, Opcodes.ACC_PRIVATE);
                    replacements.put(rhinoCls, writeAndVerify(cnRhino, rhinoCls));
                }
            }

            // 3b. MobVariantUtil.selectVariantForSpawn single-pass zero-Stream
            String mvCls = "com/crispytwig/naturalist/world/entity/variant/MobVariantUtil.class";
            String mvInt = "com/crispytwig/naturalist/world/entity/variant/MobVariantUtil";
            ClassNode cnMv = readRaw(readEntry(zf, mvCls));
            if (!hasMethod(cnMv, "oalgo$collectVariants", "(Lnet/minecraft/core/Registry;Lnet/minecraft/core/Holder;)Ljava/util/List;")) {
                pending++;
                if (!checkOnly) {
                    MethodNode col = new MethodNode(
                        Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                        "oalgo$collectVariants",
                        "(Lnet/minecraft/core/Registry;Lnet/minecraft/core/Holder;)Ljava/util/List;",
                        null, null
                    );
                    InsnList il = col.instructions;
                    LabelNode lLoop = new LabelNode();
                    LabelNode lNext = new LabelNode();
                    LabelNode lEnd = new LabelNode();
                    LabelNode lNoBiomes = new LabelNode();
                    LabelNode lHaveFb = new LabelNode();
                    LabelNode lRetFb = new LabelNode();
                    LabelNode lRetEmpty = new LabelNode();

                    // local 0=reg, 1=biome, 2=n, 3=matched, 4=fallback, 5=i, 6=opt, 7=ref, 8=mv, 9=biomesOpt
                    il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Registry", "size", "()I", true));
                    il.add(new VarInsnNode(Opcodes.ISTORE, 2));
                    il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
                    il.add(new InsnNode(Opcodes.DUP));
                    il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
                    il.add(new VarInsnNode(Opcodes.ASTORE, 3));
                    il.add(new InsnNode(Opcodes.ACONST_NULL));
                    il.add(new VarInsnNode(Opcodes.ASTORE, 4));
                    il.add(new InsnNode(Opcodes.ICONST_0));
                    il.add(new VarInsnNode(Opcodes.ISTORE, 5));

                    Object[] loopLocals = new Object[]{
                        "net/minecraft/core/Registry", "net/minecraft/core/Holder", Opcodes.INTEGER,
                        "java/util/ArrayList", "java/util/ArrayList", Opcodes.INTEGER
                    };
                    il.add(lLoop);
                    il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
                    il.add(new VarInsnNode(Opcodes.ILOAD, 5));
                    il.add(new VarInsnNode(Opcodes.ILOAD, 2));
                    il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));

                    il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    il.add(new VarInsnNode(Opcodes.ILOAD, 5));
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Registry", "get", "(I)Ljava/util/Optional;", true));
                    il.add(new VarInsnNode(Opcodes.ASTORE, 6));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 6));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
                    il.add(new JumpInsnNode(Opcodes.IFNE, lNext));

                    il.add(new VarInsnNode(Opcodes.ALOAD, 6));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
                    il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Holder$Reference"));
                    il.add(new VarInsnNode(Opcodes.ASTORE, 7));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 7));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/Holder$Reference", "value", "()Ljava/lang/Object;", false));
                    il.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/crispytwig/naturalist/world/entity/variant/MobVariant"));
                    il.add(new VarInsnNode(Opcodes.ASTORE, 8));

                    il.add(new VarInsnNode(Opcodes.ALOAD, 8));
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/crispytwig/naturalist/world/entity/variant/MobVariant", "weight", "()I", true));
                    il.add(new JumpInsnNode(Opcodes.IFLE, lNext));

                    il.add(new VarInsnNode(Opcodes.ALOAD, 8));
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/crispytwig/naturalist/world/entity/variant/MobVariant", "biomes", "()Ljava/util/Optional;", true));
                    il.add(new VarInsnNode(Opcodes.ASTORE, 9));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 9));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
                    il.add(new JumpInsnNode(Opcodes.IFEQ, lNoBiomes));

                    il.add(new VarInsnNode(Opcodes.ALOAD, 9));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
                    il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/HolderSet"));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/HolderSet", "contains", "(Lnet/minecraft/core/Holder;)Z", true));
                    il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 7));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
                    il.add(new InsnNode(Opcodes.POP));
                    il.add(new JumpInsnNode(Opcodes.GOTO, lNext));

                    // No biomes -> fallback candidate if matched is still empty
                    Object[] fbLocals = new Object[]{
                        "net/minecraft/core/Registry", "net/minecraft/core/Holder", Opcodes.INTEGER,
                        "java/util/ArrayList", "java/util/ArrayList", Opcodes.INTEGER,
                        "java/util/Optional", "net/minecraft/core/Holder$Reference",
                        "com/crispytwig/naturalist/world/entity/variant/MobVariant", "java/util/Optional"
                    };
                    il.add(lNoBiomes);
                    il.add(new FrameNode(Opcodes.F_FULL, fbLocals.length, fbLocals, 0, new Object[]{}));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "isEmpty", "()Z", false));
                    il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                    il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveFb));
                    il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
                    il.add(new InsnNode(Opcodes.DUP));
                    il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
                    il.add(new VarInsnNode(Opcodes.ASTORE, 4));
                    il.add(lHaveFb);
                    il.add(new FrameNode(Opcodes.F_FULL, fbLocals.length, fbLocals, 0, new Object[]{}));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 7));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
                    il.add(new InsnNode(Opcodes.POP));

                    il.add(lNext);
                    il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
                    il.add(new IincInsnNode(5, 1));
                    il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

                    il.add(lEnd);
                    il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "isEmpty", "()Z", false));
                    il.add(new JumpInsnNode(Opcodes.IFNE, lRetFb));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    il.add(new InsnNode(Opcodes.ARETURN));
                    il.add(lRetFb);
                    il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                    il.add(new JumpInsnNode(Opcodes.IFNULL, lRetEmpty));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                    il.add(new InsnNode(Opcodes.ARETURN));
                    il.add(lRetEmpty);
                    il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
                    il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
                    il.add(new InsnNode(Opcodes.ARETURN));

                    // Note: verify MobVariant is a class vs interface! Check bytecode of existing lambda$selectVariantForSpawn$0
                    boolean mvIsIface = false;
                    MethodNode lam0 = findMethod(cnMv, "lambda$selectVariantForSpawn$0", null);
                    if (lam0 != null) {
                        for (AbstractInsnNode ins : lam0.instructions) {
                            if (ins instanceof MethodInsnNode mi && mi.name.equals("weight")) {
                                mvIsIface = mi.itf;
                                break;
                            }
                        }
                    }
                    if (!mvIsIface) {
                        for (AbstractInsnNode ins : col.instructions) {
                            if (ins instanceof MethodInsnNode mi && mi.owner.equals("com/crispytwig/naturalist/world/entity/variant/MobVariant")) {
                                mi.setOpcode(Opcodes.INVOKEVIRTUAL);
                                mi.itf = false;
                            }
                        }
                    }
                    cnMv.methods.add(col);

                    MethodNode mSel = findMethod(cnMv, "selectVariantForSpawn",
                        "(Lnet/minecraft/world/level/ServerLevelAccessor;Lnet/minecraft/core/BlockPos;Lnet/minecraft/resources/ResourceKey;)Ljava/util/Optional;");
                    if (mSel == null) throw new IllegalStateException("Missing MobVariantUtil.selectVariantForSpawn");
                    mSel.instructions.clear();
                    mSel.tryCatchBlocks.clear();
                    mSel.localVariables = null;
                    InsnList sl = mSel.instructions;
                    LabelNode lHasReg = new LabelNode();
                    sl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    sl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/ServerLevelAccessor", "registryAccess", "()Lnet/minecraft/core/RegistryAccess;", true));
                    sl.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    sl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/RegistryAccess", "lookup", "(Lnet/minecraft/resources/ResourceKey;)Ljava/util/Optional;", true));
                    sl.add(new VarInsnNode(Opcodes.ASTORE, 3));
                    sl.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    sl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
                    sl.add(new JumpInsnNode(Opcodes.IFEQ, lHasReg));
                    sl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
                    sl.add(new InsnNode(Opcodes.ARETURN));
                    sl.add(lHasReg);
                    sl.add(new FrameNode(Opcodes.F_FULL, 4,
                        new Object[]{"net/minecraft/world/level/ServerLevelAccessor", "net/minecraft/core/BlockPos", "net/minecraft/resources/ResourceKey", "java/util/Optional"},
                        0, new Object[]{}));
                    sl.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    sl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
                    sl.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Registry"));
                    sl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    sl.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    sl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/ServerLevelAccessor", "getBiome", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/core/Holder;", true));
                    sl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, mvInt, "oalgo$collectVariants", "(Lnet/minecraft/core/Registry;Lnet/minecraft/core/Holder;)Ljava/util/List;", false));
                    sl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, mvInt, "highestPriority", "(Ljava/util/List;)Ljava/util/List;", false));
                    sl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    sl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/ServerLevelAccessor", "getRandom", "()Lnet/minecraft/util/RandomSource;", true));
                    sl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, mvInt, "weightedChoice", "(Ljava/util/List;Lnet/minecraft/util/RandomSource;)Ljava/util/Optional;", false));
                    sl.add(new InsnNode(Opcodes.ARETURN));

                    replacements.put(mvCls, writeAndVerify(cnMv, mvCls));
                }
            }
        }
        emitResult("naturalist", pending, replacements, outDir);
    }

    // ==================== 4. MOWZIES MOBS ====================
    static void processMowzie(Path jarPath, boolean checkOnly, Path outDir) throws Exception {
        int pending = 0;
        Map<String, byte[]> replacements = new LinkedHashMap<>();
        String meCls = "com/bobmowzie/mowziesmobs/server/entity/MowzieEntity.class";
        String meInt = "com/bobmowzie/mowziesmobs/server/entity/MowzieEntity";

        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ClassNode cn = readRaw(readEntry(zf, meCls));
            MethodNode mGet = findMethod(cn, "getAttackableEntityLivingBaseNearby", "(DDDD)Ljava/util/List;");
            if (mGet == null) throw new IllegalStateException("Missing MowzieEntity.getAttackableEntityLivingBaseNearby");
            boolean hasStream = false;
            for (AbstractInsnNode n : mGet.instructions) {
                if (n instanceof MethodInsnNode mi && mi.owner.startsWith("java/util/stream/")) {
                    hasStream = true;
                    break;
                }
            }
            if (hasStream) {
                pending++;
                if (!checkOnly) {
                    mGet.instructions.clear();
                    mGet.tryCatchBlocks.clear();
                    mGet.localVariables = null;
                    InsnList il = mGet.instructions;
                    // params: 0=this, 1-2=dX, 3-4=dY, 5-6=dZ, 7-8=radius
                    // locals: 9=list, 10=out, 11=i, 12=n, 13=e
                    il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, meInt, "level", "()Lnet/minecraft/world/level/Level;", false));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, meInt, "getBoundingBox", "()Lnet/minecraft/world/phys/AABB;", false));
                    il.add(new VarInsnNode(Opcodes.DLOAD, 1));
                    il.add(new VarInsnNode(Opcodes.DLOAD, 3));
                    il.add(new VarInsnNode(Opcodes.DLOAD, 5));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/AABB", "inflate", "(DDD)Lnet/minecraft/world/phys/AABB;", false));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getEntities", "(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/phys/AABB;)Ljava/util/List;", false));
                    il.add(new VarInsnNode(Opcodes.ASTORE, 9));

                    il.add(new VarInsnNode(Opcodes.ALOAD, 9));
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                    il.add(new VarInsnNode(Opcodes.ISTORE, 12));
                    il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
                    il.add(new InsnNode(Opcodes.DUP));
                    il.add(new VarInsnNode(Opcodes.ILOAD, 12));
                    il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
                    il.add(new VarInsnNode(Opcodes.ASTORE, 10));
                    il.add(new InsnNode(Opcodes.ICONST_0));
                    il.add(new VarInsnNode(Opcodes.ISTORE, 11));

                    Object[] loopLocals = new Object[]{
                        meInt, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE,
                        "java/util/List", "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER
                    };
                    LabelNode lLoop = new LabelNode();
                    LabelNode lInc = new LabelNode();
                    LabelNode lEnd = new LabelNode();

                    il.add(lLoop);
                    il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
                    il.add(new VarInsnNode(Opcodes.ILOAD, 11));
                    il.add(new VarInsnNode(Opcodes.ILOAD, 12));
                    il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 9));
                    il.add(new VarInsnNode(Opcodes.ILOAD, 11));
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                    il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/Entity"));
                    il.add(new VarInsnNode(Opcodes.ASTORE, 13));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    il.add(new VarInsnNode(Opcodes.DLOAD, 7));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 13));
                    il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, meInt, "lambda$getAttackableEntityLivingBaseNearby$0", "(DLnet/minecraft/world/entity/Entity;)Z", false));
                    il.add(new JumpInsnNode(Opcodes.IFEQ, lInc));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 10));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 13));
                    il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/LivingEntity"));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
                    il.add(new InsnNode(Opcodes.POP));
                    il.add(lInc);
                    il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
                    il.add(new IincInsnNode(11, 1));
                    il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

                    il.add(lEnd);
                    il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 10));
                    il.add(new InsnNode(Opcodes.ARETURN));

                    replacements.put(meCls, writeAndVerify(cn, meCls));
                }
            }

            // 4b. A3-17 defensive isClientSide() guard on EntityGeomancyBase & EntityPillar spawnExplosionParticles
            String[] geomClss = new String[]{
                "com/bobmowzie/mowziesmobs/server/entity/effects/geomancy/EntityGeomancyBase",
                "com/bobmowzie/mowziesmobs/server/entity/effects/geomancy/EntityPillar"
            };
            for (String gInt : geomClss) {
                String gCls = gInt + ".class";
                ClassNode cnG = readRaw(readEntry(zf, gCls));
                MethodNode mSp = findMethod(cnG, "spawnExplosionParticles", "()V");
                if (mSp == null) throw new IllegalStateException("Missing spawnExplosionParticles in " + gInt);
                boolean guarded = false;
                AbstractInsnNode head = nextReal(mSp.instructions.getFirst());
                if (head instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0) {
                    AbstractInsnNode n1 = nextReal(head.getNext());
                    AbstractInsnNode n2 = n1 == null ? null : nextReal(n1.getNext());
                    if (n1 instanceof MethodInsnNode m1 && m1.name.equals("level") && m1.desc.equals("()Lnet/minecraft/world/level/Level;")
                        && n2 instanceof MethodInsnNode m2 && m2.owner.equals("net/minecraft/world/level/Level") && m2.name.equals("isClientSide")) {
                        guarded = true;
                    }
                }
                if (!guarded) {
                    pending++;
                    if (!checkOnly) {
                        InsnList pre = new InsnList();
                        LabelNode lOrig = new LabelNode();
                        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, gInt, "level", "()Lnet/minecraft/world/level/Level;", false));
                        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
                        pre.add(new JumpInsnNode(Opcodes.IFNE, lOrig));
                        pre.add(new InsnNode(Opcodes.RETURN));
                        pre.add(lOrig);
                        pre.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                        mSp.instructions.insert(pre);
                        replacements.put(gCls, writeAndVerify(cnG, gCls));
                    }
                }
            }
        }
        emitResult("mowziesmobs", pending, replacements, outDir);
    }

    // ==================== 5. ABNORMALS SUITE ====================
    static void processAbnormals(Path jarPath, boolean checkOnly, Path outDir) throws Exception {
        int pending = 0;
        Map<String, byte[]> replacements = new LinkedHashMap<>();

        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            // 5a. Blueprint TrackedDataManager + EntityMixin T2-11 log-once
            String tdmCls = "com/teamabnormals/blueprint/common/world/storage/tracking/TrackedDataManager.class";
            String tdmInt = "com/teamabnormals/blueprint/common/world/storage/tracking/TrackedDataManager";
            String emCls = "com/teamabnormals/blueprint/core/mixin/EntityMixin.class";

            ClassNode cnTdm = readRaw(readEntry(zf, tdmCls));
            ClassNode cnEm = readRaw(readEntry(zf, emCls));
            MethodNode mRead = findMethod(cnEm, "lambda$read$0", "(Lnet/minecraft/resources/RegistryOps;Lnet/minecraft/nbt/CompoundTag;)V");
            if (mRead == null) throw new IllegalStateException("Missing EntityMixin.lambda$read$0");

            boolean tdmNeeds = !hasMethod(cnTdm, "oalgo$logUnknownTrackedDataOnce", "(Lorg/apache/logging/log4j/Logger;Ljava/lang/String;Ljava/lang/Object;)V");
            boolean emNeeds = false;
            AbstractInsnNode[] emInsns = mRead.instructions.toArray();
            for (int i = 0; i < emInsns.length; i++) {
                if (emInsns[i] instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && mi.owner.equals("org/apache/logging/log4j/Logger") && mi.name.equals("debug")
                    && mi.desc.equals("(Ljava/lang/String;Ljava/lang/Object;)V")) {
                    // Verify preceding string matches unknown Tracked Data
                    boolean matchMsg = false;
                    for (int j = Math.max(0, i - 5); j < i; j++) {
                        if (emInsns[j] instanceof LdcInsnNode ldc && ldc.cst instanceof String s && s.contains("unknown Tracked Data")) {
                            matchMsg = true;
                            break;
                        }
                    }
                    if (matchMsg) {
                        emNeeds = true;
                        if (!checkOnly) {
                            mi.setOpcode(Opcodes.INVOKESTATIC);
                            mi.owner = tdmInt;
                            mi.name = "oalgo$logUnknownTrackedDataOnce";
                            mi.desc = "(Lorg/apache/logging/log4j/Logger;Ljava/lang/String;Ljava/lang/Object;)V";
                            mi.itf = false;
                        }
                    }
                }
            }
            if (tdmNeeds || emNeeds) {
                pending++;
                if (!checkOnly) {
                    if (tdmNeeds) {
                        if (!hasField(cnTdm, "oalgo$warnedUnknownKeys", "Ljava/util/Set;")) {
                            cnTdm.fields.add(new FieldNode(
                                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                                "oalgo$warnedUnknownKeys", "Ljava/util/Set;", null, null
                            ));
                        }
                        MethodNode helper = new MethodNode(
                            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                            "oalgo$logUnknownTrackedDataOnce",
                            "(Lorg/apache/logging/log4j/Logger;Ljava/lang/String;Ljava/lang/Object;)V",
                            null, null
                        );
                        InsnList il = helper.instructions;
                        LabelNode lRet = new LabelNode();
                        LabelNode lHaveSet = new LabelNode();
                        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
                        il.add(new FieldInsnNode(Opcodes.GETSTATIC, tdmInt, "oalgo$warnedUnknownKeys", "Ljava/util/Set;"));
                        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
                        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveSet));
                        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/concurrent/ConcurrentHashMap", "newKeySet", "()Ljava/util/concurrent/ConcurrentHashMap$KeySetView;", false));
                        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
                        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, tdmInt, "oalgo$warnedUnknownKeys", "Ljava/util/Set;"));
                        il.add(lHaveSet);
                        il.add(new FrameNode(Opcodes.F_FULL, 4,
                            new Object[]{"org/apache/logging/log4j/Logger", "java/lang/String", "java/lang/Object", "java/util/Set"},
                            0, new Object[]{}));
                        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
                        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
                        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/apache/logging/log4j/Logger", "debug", "(Ljava/lang/String;Ljava/lang/Object;)V", true));
                        il.add(lRet);
                        il.add(new FrameNode(Opcodes.F_FULL, 3,
                            new Object[]{"org/apache/logging/log4j/Logger", "java/lang/String", "java/lang/Object"},
                            0, new Object[]{}));
                        il.add(new InsnNode(Opcodes.RETURN));
                        cnTdm.methods.add(helper);
                        replacements.put(tdmCls, writeAndVerify(cnTdm, tdmCls));
                    }
                    if (emNeeds) {
                        replacements.put(emCls, writeAndVerify(cnEm, emCls));
                    }
                }
            }

            // 5b. Pike.checkPikeSpawnRules zero-alloc MutableBlockPos + early exit
            String pikeCls = "com/teamabnormals/upgrade_aquatic/common/entity/animal/Pike.class";
            ClassNode cnPike = readRaw(readEntry(zf, pikeCls));
            MethodNode mPike = findMethod(cnPike, "checkPikeSpawnRules",
                "(Lnet/minecraft/world/entity/EntityType;Lnet/minecraft/world/level/LevelAccessor;Lnet/minecraft/world/entity/EntitySpawnReason;Lnet/minecraft/core/BlockPos;Lnet/minecraft/util/RandomSource;)Z");
            if (mPike == null) throw new IllegalStateException("Missing Pike.checkPikeSpawnRules");
            boolean pikeHasStream = false;
            for (AbstractInsnNode n : mPike.instructions) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("betweenClosedStream")) {
                    pikeHasStream = true;
                    break;
                }
            }
            if (pikeHasStream) {
                pending++;
                if (!checkOnly) {
                    mPike.instructions.clear();
                    mPike.tryCatchBlocks.clear();
                    mPike.localVariables = null;
                    InsnList il = mPike.instructions;
                    // params: 0=type, 1=level, 2=reason, 3=pos, 4=random
                    // locals: 5=roll(F), 6=bx(I), 7=by(I), 8=bz(I), 9=mpos, 10=count(I), 11=x(I), 12=z(I), 13=y(I)
                    LabelNode lPassBase = new LabelNode();
                    LabelNode lLoopX = new LabelNode();
                    LabelNode lLoopZ = new LabelNode();
                    LabelNode lLoopY = new LabelNode();
                    LabelNode lNextY = new LabelNode();
                    LabelNode lNextZ = new LabelNode();
                    LabelNode lNextX = new LabelNode();
                    LabelNode lFalse = new LabelNode();

                    il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                    il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/entity/animal/fish/WaterAnimal",
                        "checkSurfaceWaterAnimalSpawnRules",
                        "(Lnet/minecraft/world/entity/EntityType;Lnet/minecraft/world/level/LevelAccessor;Lnet/minecraft/world/entity/EntitySpawnReason;Lnet/minecraft/core/BlockPos;Lnet/minecraft/util/RandomSource;)Z",
                        false));
                    il.add(new JumpInsnNode(Opcodes.IFNE, lPassBase));
                    il.add(new InsnNode(Opcodes.ICONST_0));
                    il.add(new InsnNode(Opcodes.IRETURN));

                    il.add(lPassBase);
                    il.add(new FrameNode(Opcodes.F_FULL, 5,
                        new Object[]{"net/minecraft/world/entity/EntityType", "net/minecraft/world/level/LevelAccessor",
                            "net/minecraft/world/entity/EntitySpawnReason", "net/minecraft/core/BlockPos", "net/minecraft/util/RandomSource"},
                        0, new Object[]{}));

                    il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/util/RandomSource", "nextFloat", "()F", true));
                    il.add(new VarInsnNode(Opcodes.FSTORE, 5));

                    il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
                    il.add(new VarInsnNode(Opcodes.ISTORE, 6));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
                    il.add(new VarInsnNode(Opcodes.ISTORE, 7));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
                    il.add(new VarInsnNode(Opcodes.ISTORE, 8));

                    il.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/core/BlockPos$MutableBlockPos"));
                    il.add(new InsnNode(Opcodes.DUP));
                    il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/core/BlockPos$MutableBlockPos", "<init>", "()V", false));
                    il.add(new VarInsnNode(Opcodes.ASTORE, 9));
                    il.add(new InsnNode(Opcodes.ICONST_0));
                    il.add(new VarInsnNode(Opcodes.ISTORE, 10)); // count = 0

                    // x = bx - 4 .. bx + 4
                    il.add(new VarInsnNode(Opcodes.ILOAD, 6));
                    il.add(new InsnNode(Opcodes.ICONST_4));
                    il.add(new InsnNode(Opcodes.ISUB));
                    il.add(new VarInsnNode(Opcodes.ISTORE, 11));

                    Object[] xLocals = new Object[]{
                        "net/minecraft/world/entity/EntityType", "net/minecraft/world/level/LevelAccessor",
                        "net/minecraft/world/entity/EntitySpawnReason", "net/minecraft/core/BlockPos", "net/minecraft/util/RandomSource",
                        Opcodes.FLOAT, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                        "net/minecraft/core/BlockPos$MutableBlockPos", Opcodes.INTEGER, Opcodes.INTEGER
                    };
                    Object[] zLocals = Arrays.copyOf(xLocals, 13);
                    zLocals[12] = Opcodes.INTEGER;
                    Object[] yLocals = Arrays.copyOf(xLocals, 14);
                    yLocals[12] = Opcodes.INTEGER;
                    yLocals[13] = Opcodes.INTEGER;

                    il.add(lLoopX);
                    il.add(new FrameNode(Opcodes.F_FULL, xLocals.length, xLocals, 0, new Object[]{}));
                    il.add(new VarInsnNode(Opcodes.ILOAD, 11));
                    il.add(new VarInsnNode(Opcodes.ILOAD, 6));
                    il.add(new InsnNode(Opcodes.ICONST_4));
                    il.add(new InsnNode(Opcodes.IADD));
                    il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lFalse));

                    // z = bz - 4 .. bz + 4
                    il.add(new VarInsnNode(Opcodes.ILOAD, 8));
                    il.add(new InsnNode(Opcodes.ICONST_4));
                    il.add(new InsnNode(Opcodes.ISUB));
                    il.add(new VarInsnNode(Opcodes.ISTORE, 12));

                    il.add(lLoopZ);
                    il.add(new FrameNode(Opcodes.F_FULL, zLocals.length, zLocals, 0, new Object[]{}));
                    il.add(new VarInsnNode(Opcodes.ILOAD, 12));
                    il.add(new VarInsnNode(Opcodes.ILOAD, 8));
                    il.add(new InsnNode(Opcodes.ICONST_4));
                    il.add(new InsnNode(Opcodes.IADD));
                    il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lNextX));

                    // if (!level.hasChunk(x >> 4, z >> 4)) continue;
                    il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    il.add(new VarInsnNode(Opcodes.ILOAD, 11));
                    il.add(new InsnNode(Opcodes.ICONST_4));
                    il.add(new InsnNode(Opcodes.ISHR));
                    il.add(new VarInsnNode(Opcodes.ILOAD, 12));
                    il.add(new InsnNode(Opcodes.ICONST_4));
                    il.add(new InsnNode(Opcodes.ISHR));
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/LevelAccessor", "hasChunk", "(II)Z", true));
                    il.add(new JumpInsnNode(Opcodes.IFEQ, lNextZ));

                    // y = by - 6 .. by + 3
                    il.add(new VarInsnNode(Opcodes.ILOAD, 7));
                    il.add(new IntInsnNode(Opcodes.BIPUSH, 6));
                    il.add(new InsnNode(Opcodes.ISUB));
                    il.add(new VarInsnNode(Opcodes.ISTORE, 13));

                    il.add(lLoopY);
                    il.add(new FrameNode(Opcodes.F_FULL, yLocals.length, yLocals, 0, new Object[]{}));
                    il.add(new VarInsnNode(Opcodes.ILOAD, 13));
                    il.add(new VarInsnNode(Opcodes.ILOAD, 7));
                    il.add(new InsnNode(Opcodes.ICONST_3));
                    il.add(new InsnNode(Opcodes.IADD));
                    il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lNextZ));

                    il.add(new VarInsnNode(Opcodes.ALOAD, 9));
                    il.add(new VarInsnNode(Opcodes.ILOAD, 11));
                    il.add(new VarInsnNode(Opcodes.ILOAD, 13));
                    il.add(new VarInsnNode(Opcodes.ILOAD, 12));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos$MutableBlockPos", "set", "(III)Lnet/minecraft/core/BlockPos$MutableBlockPos;", false));
                    il.add(new InsnNode(Opcodes.POP));

                    il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 9));
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/LevelAccessor", "getBlockState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", true));
                    il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/teamabnormals/upgrade_aquatic/core/other/tags/UABlockTags", "PIKE_SPAWNABLE_IN", "Lnet/minecraft/tags/TagKey;"));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "is", "(Lnet/minecraft/tags/TagKey;)Z", false));
                    il.add(new JumpInsnNode(Opcodes.IFEQ, lNextY));

                    il.add(new IincInsnNode(10, 1));
                    il.add(new VarInsnNode(Opcodes.FLOAD, 5));
                    il.add(new LdcInsnNode(Float.valueOf(0.05f)));
                    il.add(new VarInsnNode(Opcodes.ILOAD, 10));
                    il.add(new InsnNode(Opcodes.I2F));
                    il.add(new InsnNode(Opcodes.FMUL));
                    il.add(new InsnNode(Opcodes.FCMPG));
                    il.add(new JumpInsnNode(Opcodes.IFGE, lNextY));
                    il.add(new InsnNode(Opcodes.ICONST_1));
                    il.add(new InsnNode(Opcodes.IRETURN));

                    il.add(lNextY);
                    il.add(new FrameNode(Opcodes.F_FULL, yLocals.length, yLocals, 0, new Object[]{}));
                    il.add(new IincInsnNode(13, 1));
                    il.add(new JumpInsnNode(Opcodes.GOTO, lLoopY));

                    il.add(lNextZ);
                    il.add(new FrameNode(Opcodes.F_FULL, zLocals.length, zLocals, 0, new Object[]{}));
                    il.add(new IincInsnNode(12, 1));
                    il.add(new JumpInsnNode(Opcodes.GOTO, lLoopZ));

                    il.add(lNextX);
                    il.add(new FrameNode(Opcodes.F_FULL, xLocals.length, xLocals, 0, new Object[]{}));
                    il.add(new IincInsnNode(11, 1));
                    il.add(new JumpInsnNode(Opcodes.GOTO, lLoopX));

                    il.add(lFalse);
                    il.add(new FrameNode(Opcodes.F_FULL, xLocals.length, xLocals, 0, new Object[]{}));
                    il.add(new InsnNode(Opcodes.ICONST_0));
                    il.add(new InsnNode(Opcodes.IRETURN));

                    replacements.put(pikeCls, writeAndVerify(cnPike, pikeCls));
                }
            }
        }
        emitResult("abnormals", pending, replacements, outDir);
    }

    // ==================== 6. ARPHEX ====================
    static final Set<String> DEAD_ENTITY_TICK_PROCS = Set.of(
        "net/arphex/procedures/AnimationTransferProcedure.class",
        "net/arphex/procedures/ClimbingProcedure.class",
        "net/arphex/procedures/RushScareSolidBoundingBoxConditionProcedure.class",
        "net/arphex/procedures/SpiderMothDwellerBoundingBoxScaleProcedure.class",
        "net/arphex/procedures/BloodWormEntityVisualScaleProcedure.class",
        "net/arphex/procedures/ScorpioidBloodlusterEntityVisualScaleProcedure.class",
        "net/arphex/procedures/SpiderMothDwellerEntityVisualScaleProcedure.class"
    );

    static void addSortByDistHelper(ClassNode cn) {
        if (hasMethod(cn, "oalgo$sortByDist", "(Ljava/util/List;Ljava/util/function/ToDoubleFunction;)Ljava/util/List;")) return;
        MethodNode m = new MethodNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$sortByDist",
            "(Ljava/util/List;Ljava/util/function/ToDoubleFunction;)Ljava/util/List;",
            null, null
        );
        InsnList il = m.instructions;
        LabelNode lSort = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lSort));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lSort);
        il.add(new FrameNode(Opcodes.F_FULL, 2,
            new Object[]{"java/util/List", "java/util/function/ToDoubleFunction"},
            0, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Comparator", "comparingDouble", "(Ljava/util/function/ToDoubleFunction;)Ljava/util/Comparator;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "sort", "(Ljava/util/Comparator;)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(m);
    }

    static boolean removeAnnotation(List<AnnotationNode> anns, String desc) {
        if (anns == null) return false;
        return anns.removeIf(a -> desc.equals(a.desc));
    }

    static int rewriteArphexStreamSort(ClassNode cn, boolean checkOnly) {
        int count = 0;
        for (MethodNode mn : cn.methods) {
            if (mn.instructions == null || mn.name.startsWith("oalgo$")) continue;
            AbstractInsnNode n = mn.instructions.getFirst();
            while (n != null) {
                AbstractInsnNode next = n.getNext();
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && mi.owner.equals("java/util/List") && mi.name.equals("stream") && mi.desc.equals("()Ljava/util/stream/Stream;")) {
                    AbstractInsnNode a1 = nextReal(mi.getNext());
                    AbstractInsnNode a2 = a1 == null ? null : nextReal(a1.getNext());
                    AbstractInsnNode a3 = a2 == null ? null : nextReal(a2.getNext());
                    AbstractInsnNode a4 = a3 == null ? null : nextReal(a3.getNext());
                    AbstractInsnNode a5 = a4 == null ? null : nextReal(a4.getNext());
                    if (a1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD
                        && a2 instanceof InvokeDynamicInsnNode idy && idy.desc.endsWith(")Ljava/util/function/ToDoubleFunction;")
                        && a3 instanceof MethodInsnNode mCmp && mCmp.getOpcode() == Opcodes.INVOKESTATIC
                        && mCmp.owner.equals("java/util/Comparator") && mCmp.name.equals("comparingDouble")
                        && mCmp.desc.equals("(Ljava/util/function/ToDoubleFunction;)Ljava/util/Comparator;")
                        && a4 instanceof MethodInsnNode mSort && mSort.owner.equals("java/util/stream/Stream")
                        && mSort.name.equals("sorted") && mSort.desc.equals("(Ljava/util/Comparator;)Ljava/util/stream/Stream;")
                        && a5 instanceof MethodInsnNode mToList && mToList.owner.equals("java/util/stream/Stream")
                        && mToList.name.equals("toList") && mToList.desc.equals("()Ljava/util/List;")) {
                        count++;
                        if (!checkOnly) {
                            next = mToList.getNext();
                            mn.instructions.remove(mi);
                            mn.instructions.remove(mCmp);
                            mn.instructions.remove(mSort);
                            mToList.setOpcode(Opcodes.INVOKESTATIC);
                            mToList.owner = "net/arphex/extras/ExtraProceduresSupport";
                            mToList.name = "oalgo$sortByDist";
                            mToList.desc = "(Ljava/util/List;Ljava/util/function/ToDoubleFunction;)Ljava/util/List;";
                            mToList.itf = false;
                        }
                    }
                }
                n = next;
            }
        }
        return count;
    }

    static int rewriteArphexSetBaseValue(ClassNode cn, boolean checkOnly) {
        if (!cn.name.startsWith("net/arphex/procedures/")) return 0;
        int count = 0;
        for (MethodNode mn : cn.methods) {
            if (mn.instructions == null || mn.name.startsWith("oalgo$") || mn.name.equals("<clinit>")) continue;
            AbstractInsnNode[] arr = mn.instructions.toArray();
            for (int i = 0; i < arr.length; i++) {
                if (arr[i] instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals("net/minecraft/world/entity/ai/attributes/AttributeInstance")
                    && mi.name.equals("setBaseValue") && mi.desc.equals("(D)V")) {
                    boolean hasGetBase = false;
                    for (int j = Math.max(0, i - 20); j < i; j++) {
                        if (arr[j] instanceof MethodInsnNode m2 && m2.name.equals("getBaseValue")) {
                            hasGetBase = true;
                            break;
                        }
                    }
                    if (!hasGetBase) {
                        count++;
                        if (!checkOnly) {
                            mi.setOpcode(Opcodes.INVOKESTATIC);
                            mi.owner = "net/arphex/extras/ExtraProceduresSupport";
                            mi.name = "oalgo$setBaseValueIfChanged";
                            mi.desc = "(Lnet/minecraft/world/entity/ai/attributes/AttributeInstance;D)V";
                            mi.itf = false;
                        }
                    }
                }
            }
        }
        return count;
    }

    static int hoistConstantIdentifiers(ClassNode cn, boolean checkOnly) {
        if (isMixinOrInterface(cn)) return 0;
        // Map key -> [kind("P"/"T"/"F"), arg1, arg2OrNull, helperIdx]
        Map<String, String[]> cacheSpecs = new LinkedHashMap<>();
        int nextIdx = 0;
        while (hasField(cn, "oalgo$id$" + nextIdx, null) || hasMethod(cn, "oalgo$getId$" + nextIdx, null)) {
            nextIdx++;
        }
        int sites = 0;

        for (MethodNode mn : cn.methods) {
            if (mn.instructions == null || mn.name.equals("<clinit>") || mn.name.startsWith("oalgo$")) continue;
            AbstractInsnNode n = mn.instructions.getFirst();
            while (n != null) {
                AbstractInsnNode next = n.getNext();
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals("net/minecraft/resources/Identifier")) {
                    if ((mi.name.equals("parse") || mi.name.equals("tryParse"))
                        && mi.desc.equals("(Ljava/lang/String;)Lnet/minecraft/resources/Identifier;")) {
                        // STRICT adjacency check (no LabelNode/FrameNode between LDC and INVOKESTATIC!)
                        AbstractInsnNode prev = mi.getPrevious();
                        if (prev instanceof LdcInsnNode ldc && ldc.cst instanceof String s) {
                            sites++;
                            if (!checkOnly) {
                                String kind = mi.name.equals("parse") ? "P" : "T";
                                String key = kind + "\u0000" + s;
                                String[] spec = cacheSpecs.get(key);
                                if (spec == null) {
                                    spec = new String[]{kind, s, null, String.valueOf(nextIdx++)};
                                    cacheSpecs.put(key, spec);
                                }
                                mn.instructions.remove(ldc);
                                mi.owner = cn.name;
                                mi.name = "oalgo$getId$" + spec[3];
                                mi.desc = "()Lnet/minecraft/resources/Identifier;";
                                mi.itf = false;
                            }
                        }
                    } else if (mi.name.equals("fromNamespaceAndPath")
                        && mi.desc.equals("(Ljava/lang/String;Ljava/lang/String;)Lnet/minecraft/resources/Identifier;")) {
                        AbstractInsnNode p1 = mi.getPrevious();
                        AbstractInsnNode p2 = (p1 instanceof LdcInsnNode) ? p1.getPrevious() : null;
                        if (p1 instanceof LdcInsnNode l2 && l2.cst instanceof String s2
                            && p2 instanceof LdcInsnNode l1 && l1.cst instanceof String s1) {
                            sites++;
                            if (!checkOnly) {
                                String key = "F\u0000" + s1 + "\u0000" + s2;
                                String[] spec = cacheSpecs.get(key);
                                if (spec == null) {
                                    spec = new String[]{"F", s1, s2, String.valueOf(nextIdx++)};
                                    cacheSpecs.put(key, spec);
                                }
                                mn.instructions.remove(l1);
                                mn.instructions.remove(l2);
                                mi.owner = cn.name;
                                mi.name = "oalgo$getId$" + spec[3];
                                mi.desc = "()Lnet/minecraft/resources/Identifier;";
                                mi.itf = false;
                            }
                        }
                    }
                }
                n = next;
            }
        }

        if (!checkOnly && !cacheSpecs.isEmpty()) {
            for (String[] spec : cacheSpecs.values()) {
                String kind = spec[0];
                String s1 = spec[1];
                String s2 = spec[2];
                String idx = spec[3];
                String fname = "oalgo$id$" + idx;
                String mname = "oalgo$getId$" + idx;
                cn.fields.add(new FieldNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    fname, "Lnet/minecraft/resources/Identifier;", null, null
                ));
                MethodNode g = new MethodNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    mname, "()Lnet/minecraft/resources/Identifier;", null, null
                );
                InsnList il = g.instructions;
                LabelNode lRet = new LabelNode();
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, fname, "Lnet/minecraft/resources/Identifier;"));
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
                il.add(new InsnNode(Opcodes.POP));
                if (kind.equals("P")) {
                    il.add(new LdcInsnNode(s1));
                    il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/resources/Identifier", "parse", "(Ljava/lang/String;)Lnet/minecraft/resources/Identifier;", false));
                } else if (kind.equals("T")) {
                    il.add(new LdcInsnNode(s1));
                    il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/resources/Identifier", "tryParse", "(Ljava/lang/String;)Lnet/minecraft/resources/Identifier;", false));
                } else {
                    il.add(new LdcInsnNode(s1));
                    il.add(new LdcInsnNode(s2));
                    il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/resources/Identifier", "fromNamespaceAndPath", "(Ljava/lang/String;Ljava/lang/String;)Lnet/minecraft/resources/Identifier;", false));
                }
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, fname, "Lnet/minecraft/resources/Identifier;"));
                il.add(lRet);
                il.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 1, new Object[]{"net/minecraft/resources/Identifier"}));
                il.add(new InsnNode(Opcodes.ARETURN));
                cn.methods.add(g);
            }
        }
        return sites;
    }

    static void processArphex(Path jarPath, boolean checkOnly, Path outDir) throws Exception {
        int pending = 0;
        int streamSites = 0, setBaseSites = 0, idSites = 0, deadSubs = 0;
        Map<String, byte[]> replacements = new LinkedHashMap<>();

        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            // 6a. ExtraProceduresSupport helpers
            String epsCls = "net/arphex/extras/ExtraProceduresSupport.class";
            ClassNode cnEps = readRaw(readEntry(zf, epsCls));
            boolean epsChanged = false;
            if (!hasMethod(cnEps, "oalgo$sortByDist", "(Ljava/util/List;Ljava/util/function/ToDoubleFunction;)Ljava/util/List;")) {
                pending++;
                epsChanged = true;
                if (!checkOnly) addSortByDistHelper(cnEps);
            }
            if (!hasMethod(cnEps, "oalgo$setBaseValueIfChanged", "(Lnet/minecraft/world/entity/ai/attributes/AttributeInstance;D)V")) {
                pending++;
                epsChanged = true;
                if (!checkOnly) addSetBaseValueHelper(cnEps, Opcodes.ACC_PUBLIC);
            }
            int epsIds = hoistConstantIdentifiers(cnEps, checkOnly);
            if (epsIds > 0) { pending++; idSites += epsIds; epsChanged = true; }
            if (epsChanged && !checkOnly) {
                replacements.put(epsCls, writeAndVerify(cnEps, epsCls));
            }

            // 6b. EntityAnimationFactory.onEntityTick fast-exit
            String eafCls = "net/arphex/init/EntityAnimationFactory.class";
            String eafInt = "net/arphex/init/EntityAnimationFactory";
            ClassNode cnEaf = readRaw(readEntry(zf, eafCls));
            if (!hasMethod(cnEaf, "oalgo$isArphexEntity", "(Lnet/neoforged/neoforge/event/tick/EntityTickEvent$Pre;)Z")) {
                pending++;
                if (!checkOnly) {
                    MethodNode h = new MethodNode(
                        Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                        "oalgo$isArphexEntity",
                        "(Lnet/neoforged/neoforge/event/tick/EntityTickEvent$Pre;)Z",
                        null, null
                    );
                    InsnList hl = h.instructions;
                    LabelNode lFalse = new LabelNode();
                    hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    hl.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
                    hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/tick/EntityTickEvent$Pre", "getEntity", "()Lnet/minecraft/world/entity/Entity;", false));
                    hl.add(new VarInsnNode(Opcodes.ASTORE, 1));
                    hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    hl.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
                    hl.add(new LdcInsnNode("net.arphex.entity"));
                    hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
                    hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getPackageName", "()Ljava/lang/String;", false));
                    hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
                    hl.add(new InsnNode(Opcodes.IRETURN));
                    hl.add(lFalse);
                    hl.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"net/neoforged/neoforge/event/tick/EntityTickEvent$Pre"}, 0, new Object[]{}));
                    hl.add(new InsnNode(Opcodes.ICONST_0));
                    hl.add(new InsnNode(Opcodes.IRETURN));
                    cnEaf.methods.add(h);

                    MethodNode mTick = findMethod(cnEaf, "onEntityTick", "(Lnet/neoforged/neoforge/event/tick/EntityTickEvent$Pre;)V");
                    if (mTick == null) throw new IllegalStateException("Missing EntityAnimationFactory.onEntityTick");
                    InsnList pre = new InsnList();
                    LabelNode lOrig = new LabelNode();
                    pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, eafInt, "oalgo$isArphexEntity", "(Lnet/neoforged/neoforge/event/tick/EntityTickEvent$Pre;)Z", false));
                    pre.add(new JumpInsnNode(Opcodes.IFNE, lOrig));
                    pre.add(new InsnNode(Opcodes.RETURN));
                    pre.add(lOrig);
                    pre.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                    mTick.instructions.insert(pre);
                    replacements.put(eafCls, writeAndVerify(cnEaf, eafCls));
                }
            }

            // 6c. RenderTest7Procedure.extractShapes per-frame gate
            String rt7Cls = "net/arphex/procedures/RenderTest7Procedure.class";
            String rt7Int = "net/arphex/procedures/RenderTest7Procedure";
            ClassNode cnRt7 = readRaw(readEntry(zf, rt7Cls));
            boolean rt7Changed = false;
            if (!hasMethod(cnRt7, "oalgo$shouldRun", "(Lnet/neoforged/neoforge/client/event/ExtractLevelRenderStateEvent;)Z")) {
                pending++;
                rt7Changed = true;
                if (!checkOnly) {
                    MethodNode sr = new MethodNode(
                        Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                        "oalgo$shouldRun",
                        "(Lnet/neoforged/neoforge/client/event/ExtractLevelRenderStateEvent;)Z",
                        null, null
                    );
                    InsnList sl = sr.instructions;
                    LabelNode lCheckLaser = new LabelNode();
                    LabelNode lFalse = new LabelNode();
                    sl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    sl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/arphex/extras/ExtraProceduresSupport",
                        "oalgo$hasArphexActivity", "(Lnet/neoforged/neoforge/client/event/ExtractLevelRenderStateEvent;)Z", false));
                    sl.add(new JumpInsnNode(Opcodes.IFEQ, lCheckLaser));
                    sl.add(new InsnNode(Opcodes.ICONST_1));
                    sl.add(new InsnNode(Opcodes.IRETURN));

                    sl.add(lCheckLaser);
                    sl.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"net/neoforged/neoforge/client/event/ExtractLevelRenderStateEvent"}, 0, new Object[]{}));
                    sl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    sl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/client/event/ExtractLevelRenderStateEvent", "getCamera", "()Lnet/minecraft/client/Camera;", false));
                    sl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/Camera", "entity", "()Lnet/minecraft/world/entity/Entity;", false));
                    sl.add(new VarInsnNode(Opcodes.ASTORE, 1));
                    sl.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    sl.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/player/Player"));
                    sl.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
                    sl.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    sl.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/arphex/network/ArphexModVariables", "PLAYER_VARIABLES", "Ljava/util/function/Supplier;"));
                    sl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "getData", "(Ljava/util/function/Supplier;)Ljava/lang/Object;", false));
                    sl.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/arphex/network/ArphexModVariables$PlayerVariables"));
                    sl.add(new VarInsnNode(Opcodes.ASTORE, 2));
                    sl.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    sl.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
                    sl.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    sl.add(new FieldInsnNode(Opcodes.GETFIELD, "net/arphex/network/ArphexModVariables$PlayerVariables", "laser_emitter_near", "D"));
                    sl.add(new InsnNode(Opcodes.DCONST_0));
                    sl.add(new InsnNode(Opcodes.DCMPL));
                    sl.add(new JumpInsnNode(Opcodes.IFLE, lFalse));
                    sl.add(new InsnNode(Opcodes.ICONST_1));
                    sl.add(new InsnNode(Opcodes.IRETURN));

                    sl.add(lFalse);
                    sl.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"net/neoforged/neoforge/client/event/ExtractLevelRenderStateEvent"}, 0, new Object[]{}));
                    sl.add(new InsnNode(Opcodes.ICONST_0));
                    sl.add(new InsnNode(Opcodes.IRETURN));
                    cnRt7.methods.add(sr);

                    MethodNode mExt = findMethod(cnRt7, "extractShapes", "(Lnet/neoforged/neoforge/client/event/ExtractLevelRenderStateEvent;)V");
                    if (mExt == null) throw new IllegalStateException("Missing RenderTest7Procedure.extractShapes");
                    InsnList pre = new InsnList();
                    LabelNode lOrig = new LabelNode();
                    pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, rt7Int, "oalgo$shouldRun", "(Lnet/neoforged/neoforge/client/event/ExtractLevelRenderStateEvent;)Z", false));
                    pre.add(new JumpInsnNode(Opcodes.IFNE, lOrig));
                    pre.add(new InsnNode(Opcodes.RETURN));
                    pre.add(lOrig);
                    pre.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                    mExt.instructions.insert(pre);
                }
            }
            int rt7Ids = hoistConstantIdentifiers(cnRt7, checkOnly);
            if (rt7Ids > 0) { pending++; idSites += rt7Ids; rt7Changed = true; }
            if (rt7Changed && !checkOnly) {
                replacements.put(rt7Cls, writeAndVerify(cnRt7, rt7Cls));
            }

            // 6d. ArphexModVariables.onWorldTick empty-dim & overworld guard
            String amvCls = "net/arphex/network/ArphexModVariables.class";
            String amvInt = "net/arphex/network/ArphexModVariables";
            ClassNode cnAmv = readRaw(readEntry(zf, amvCls));
            boolean amvChanged = false;
            MethodNode mWt = findMethod(cnAmv, "onWorldTick", "(Lnet/neoforged/neoforge/event/tick/LevelTickEvent$Post;)V");
            if (mWt == null) throw new IllegalStateException("Missing ArphexModVariables.onWorldTick");
            boolean wtGuarded = false;
            for (AbstractInsnNode n : mWt.instructions) {
                if (n instanceof FieldInsnNode fi && fi.owner.equals("net/minecraft/world/level/Level") && fi.name.equals("OVERWORLD")) {
                    wtGuarded = true;
                    break;
                }
            }
            if (!wtGuarded) {
                pending++;
                amvChanged = true;
                if (!checkOnly) {
                    mWt.instructions.clear();
                    mWt.tryCatchBlocks.clear();
                    mWt.localVariables = null;
                    InsnList il = mWt.instructions;
                    LabelNode lMap = new LabelNode();
                    LabelNode lRet = new LabelNode();
                    // local 0=event, 1=level, 2=serverLevel, 3=worldVars, 4=mapVars
                    il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/tick/LevelTickEvent$Post", "getLevel", "()Lnet/minecraft/world/level/Level;", false));
                    il.add(new VarInsnNode(Opcodes.ASTORE, 1));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerLevel"));
                    il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerLevel"));
                    il.add(new VarInsnNode(Opcodes.ASTORE, 2));

                    // if (!serverLevel.players().isEmpty()) { WorldVariables ... }
                    il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "players", "()Ljava/util/List;", false));
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
                    il.add(new JumpInsnNode(Opcodes.IFNE, lMap));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/arphex/network/ArphexModVariables$WorldVariables", "get", "(Lnet/minecraft/world/level/LevelAccessor;)Lnet/arphex/network/ArphexModVariables$WorldVariables;", false));
                    il.add(new VarInsnNode(Opcodes.ASTORE, 3));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    il.add(new JumpInsnNode(Opcodes.IFNULL, lMap));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/arphex/network/ArphexModVariables$WorldVariables", "_syncDirty", "Z"));
                    il.add(new JumpInsnNode(Opcodes.IFEQ, lMap));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, amvInt, "oalgo$syncWorldVarsIfChanged", "(Lnet/minecraft/server/level/ServerLevel;Lnet/arphex/network/ArphexModVariables$WorldVariables;)V", false));

                    // if (serverLevel.dimension() == Level.OVERWORLD) { MapVariables ... }
                    il.add(lMap);
                    il.add(new FrameNode(Opcodes.F_FULL, 3,
                        new Object[]{"net/neoforged/neoforge/event/tick/LevelTickEvent$Post", "net/minecraft/world/level/Level", "net/minecraft/server/level/ServerLevel"},
                        0, new Object[]{}));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "dimension", "()Lnet/minecraft/resources/ResourceKey;", false));
                    il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/Level", "OVERWORLD", "Lnet/minecraft/resources/ResourceKey;"));
                    il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lRet));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/arphex/network/ArphexModVariables$MapVariables", "get", "(Lnet/minecraft/world/level/LevelAccessor;)Lnet/arphex/network/ArphexModVariables$MapVariables;", false));
                    il.add(new VarInsnNode(Opcodes.ASTORE, 4));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                    il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                    il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/arphex/network/ArphexModVariables$MapVariables", "_syncDirty", "Z"));
                    il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                    il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, amvInt, "oalgo$syncMapVarsIfChanged", "(Lnet/minecraft/server/level/ServerLevel;Lnet/arphex/network/ArphexModVariables$MapVariables;)V", false));

                    il.add(lRet);
                    il.add(new FrameNode(Opcodes.F_FULL, 2,
                        new Object[]{"net/neoforged/neoforge/event/tick/LevelTickEvent$Post", "net/minecraft/world/level/Level"},
                        0, new Object[]{}));
                    il.add(new InsnNode(Opcodes.RETURN));
                }
            }
            int amvIds = hoistConstantIdentifiers(cnAmv, checkOnly);
            if (amvIds > 0) { pending++; idSites += amvIds; amvChanged = true; }
            if (amvChanged && !checkOnly) {
                replacements.put(amvCls, writeAndVerify(cnAmv, amvCls));
            }

            // 6e. Sweep all other net/arphex/*.class for:
            //   - 7 dead/pure-scale @EventBusSubscriber EntityTickEvent$Pre handlers
            //   - 232x stream().sorted(comparingDouble).toList() -> ExtraProceduresSupport.oalgo$sortByDist
            //   - 35x unguarded setBaseValue -> ExtraProceduresSupport.oalgo$setBaseValueIfChanged
            //   - 1,168x constant Identifier.parse / tryParse / fromNamespaceAndPath hoisting
            Set<String> alreadyHandled = Set.of(
                epsCls, eafCls, rt7Cls, amvCls,
                "net/arphex/mixin/GeckoIrisMixinGate.class",
                "net/arphex/mixin/IrisSodiumTerrainTextureMixin.class"
            );
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                String fn = ze.getName();
                if (!fn.endsWith(".class") || !fn.startsWith("net/arphex/") || alreadyHandled.contains(fn)) continue;
                byte[] raw;
                try (InputStream is = zf.getInputStream(ze)) {
                    raw = is.readAllBytes();
                }
                ClassNode cn = readRaw(raw);
                boolean modified = false;

                if (DEAD_ENTITY_TICK_PROCS.contains(fn)) {
                    boolean hasEbs = cn.visibleAnnotations != null && cn.visibleAnnotations.stream()
                        .anyMatch(a -> "Lnet/neoforged/fml/common/EventBusSubscriber;".equals(a.desc));
                    MethodNode mTick = findMethod(cn, "onEntityTick", "(Lnet/neoforged/neoforge/event/tick/EntityTickEvent$Pre;)V");
                    boolean hasSub = mTick != null && mTick.visibleAnnotations != null && mTick.visibleAnnotations.stream()
                        .anyMatch(a -> "Lnet/neoforged/bus/api/SubscribeEvent;".equals(a.desc));
                    if (hasEbs || hasSub) {
                        deadSubs++;
                        pending++;
                        modified = true;
                        if (!checkOnly) {
                            removeAnnotation(cn.visibleAnnotations, "Lnet/neoforged/fml/common/EventBusSubscriber;");
                            if (mTick != null) {
                                removeAnnotation(mTick.visibleAnnotations, "Lnet/neoforged/bus/api/SubscribeEvent;");
                            }
                        }
                    }
                }

                if (!isMixinOrInterface(cn)) {
                    int s = rewriteArphexStreamSort(cn, checkOnly);
                    if (s > 0) { streamSites += s; pending++; modified = true; }
                    int sb = rewriteArphexSetBaseValue(cn, checkOnly);
                    if (sb > 0) { setBaseSites += sb; pending++; modified = true; }
                    int ids = hoistConstantIdentifiers(cn, checkOnly);
                    if (ids > 0) { idSites += ids; pending++; modified = true; }
                }

                if (modified && !checkOnly) {
                    replacements.put(fn, writeAndVerify(cn, fn));
                }
            }
        }
        System.out.println("STATS arphex: deadSubs=" + deadSubs + " streamSites=" + streamSites + " setBaseSites=" + setBaseSites + " idSites=" + idSites);
        emitResult("arphex", pending, replacements, outDir);
    }

    static byte[] readEntry(ZipFile zf, String name) throws IOException {
        ZipEntry ze = zf.getEntry(name);
        if (ze == null) throw new FileNotFoundException("Missing entry: " + name);
        try (InputStream is = zf.getInputStream(ze)) {
            return is.readAllBytes();
        }
    }

    static void emitResult(String tag, int pending, Map<String, byte[]> replacements, Path outDir) throws IOException {
        System.out.println("RESULT " + tag + " pending=" + pending + " written=" + replacements.size());
        if (outDir != null && !replacements.isEmpty()) {
            Path manifest = outDir.resolve("manifest.txt");
            List<String> lines = new ArrayList<>();
            int idx = 0;
            for (var e : replacements.entrySet()) {
                Path bin = outDir.resolve("cls_" + (idx++) + ".class");
                Files.write(bin, e.getValue());
                lines.add(e.getKey() + "\t" + bin.getFileName());
            }
            Files.write(manifest, lines);
        }
    }

    public static void main(String[] args) throws Exception {
        String target = args[0];
        boolean checkOnly = args[1].equals("check");
        Path jarPath = Path.of(args[2]);
        Path outDir = args.length > 3 ? Path.of(args[3]) : null;
        switch (target) {
            case "ecologics" -> processEcologics(jarPath, checkOnly, outDir);
            case "friendsandfoes" -> processFriendsAndFoes(jarPath, checkOnly, outDir);
            case "naturalist" -> processNaturalist(jarPath, checkOnly, outDir);
            case "mowziesmobs" -> processMowzie(jarPath, checkOnly, outDir);
            case "abnormals" -> processAbnormals(jarPath, checkOnly, outDir);
            case "arphex" -> processArphex(jarPath, checkOnly, outDir);
            default -> throw new IllegalArgumentException("Unknown target: " + target);
        }
    }
}
"""


def _check_json_updates(jar_name: str, jar_path: Path) -> tuple[dict[str, bytes], set[str]]:
    """Compute required JSON/resource replacements and deleted entries for a JAR."""
    repls: dict[str, bytes] = {}
    deletes: set[str] = set()
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())

        if jar_name == JAR_ECOLOGICS:
            # Mixin compat JAVA_21 -> JAVA_25
            fn = "ecologics-common.mixins.json"
            if fn in names:
                raw = zf.read(fn).decode("utf-8")
                obj = json.loads(raw)
                if obj.get("compatibilityLevel") != "JAVA_25":
                    obj["compatibilityLevel"] = "JAVA_25"
                    repls[fn] = (json.dumps(obj, indent=2) + "\n").encode("utf-8")
            # A5-J14 missing texture
            mfn = "assets/ecologics/models/coaster/maple_pancake.json"
            if mfn in names:
                raw = zf.read(mfn).decode("utf-8")
                obj = json.loads(raw)
                tex = obj.get("textures", {})
                if tex.get("pancake") == "ecologics:block/coaster/maple_pancake":
                    tex["pancake"] = "ecologics:block/maple_pancakes_pancake"
                    repls[mfn] = (json.dumps(obj, indent=2) + "\n").encode("utf-8")

        elif jar_name == JAR_MOWZIE:
            # Prune 2 missing monastery dead-end NBTs
            pfn = "data/mowziesmobs/worldgen/template_pool/monastery/dead_end_connect_pool.json"
            if pfn in names:
                obj = json.loads(zf.read(pfn).decode("utf-8"))
                missing_locs = {
                    "mowziesmobs:monastery/monastery_wall_straight_deadend",
                    "mowziesmobs:monastery/monastery_wall_corner_deadend",
                }
                elems = obj.get("elements", [])
                kept = [
                    e for e in elems
                    if not (isinstance(e, dict) and isinstance(e.get("element"), dict)
                            and e["element"].get("location") in missing_locs)
                ]
                if len(kept) != len(elems):
                    obj["elements"] = kept
                    repls[pfn] = (json.dumps(obj, indent=2) + "\n").encode("utf-8")

        elif jar_name == JAR_ABNORMALS:
            # T2-11 mixin compat JAVA_21 -> JAVA_25
            for fn in ("autumnity.mixins.json", "blueprint.mixins.json", "buzzier_bees.mixins.json"):
                if fn in names:
                    obj = json.loads(zf.read(fn).decode("utf-8"))
                    if obj.get("compatibilityLevel") != "JAVA_25":
                        obj["compatibilityLevel"] = "JAVA_25"
                        repls[fn] = (json.dumps(obj, indent=2) + "\n").encode("utf-8")
            # A5-J14 passion_vine texture typo
            pv = "assets/atmospheric/models/block/passion_vine.json"
            if pv in names:
                obj = json.loads(zf.read(pv).decode("utf-8"))
                tex = obj.get("textures", {})
                changed = False
                for k in ("particle", "vine"):
                    if tex.get(k) == "atmospheric:block/passion_vine_stage_1":
                        tex[k] = "atmospheric:block/passion_vine_stage1"
                        changed = True
                if changed:
                    repls[pv] = (json.dumps(obj, indent=2) + "\n").encode("utf-8")

        elif jar_name == JAR_ARPHEX:
            # Remove dead legacy OpenGL mixin + gate class
            mfn = "arphex.gecko_pet_death_messages.mixins.json"
            if mfn in names:
                obj = json.loads(zf.read(mfn).decode("utf-8"))
                changed = False
                if obj.get("plugin") == "net.arphex.mixin.GeckoIrisMixinGate":
                    obj.pop("plugin", None)
                    changed = True
                client = obj.get("client")
                if isinstance(client, list) and "IrisSodiumTerrainTextureMixin" in client:
                    obj["client"] = [x for x in client if x != "IrisSodiumTerrainTextureMixin"]
                    changed = True
                if changed:
                    repls[mfn] = (json.dumps(obj, indent=2) + "\n").encode("utf-8")
            for dead_cls in (
                "net/arphex/mixin/GeckoIrisMixinGate.class",
                "net/arphex/mixin/IrisSodiumTerrainTextureMixin.class",
            ):
                if dead_cls in names:
                    deletes.add(dead_cls)

    return repls, deletes


def _rewrite_jar(jar_path: Path, replacements: dict[str, bytes], deletes: set[str]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".s50tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                fn = info.filename
                if fn in seen:
                    continue
                seen.add(fn)
                if fn in deletes or is_signature_entry(fn):
                    continue
                data = replacements.get(fn)
                if data is None:
                    data = zin.read(info)
                fn_low = fn.lower()
                out_zi = zipfile.ZipInfo(fn, date_time=info.date_time)
                out_zi.external_attr = info.external_attr
                out_zi.create_system = info.create_system
                out_zi.comment = info.comment
                if info.is_dir() or (fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar")):
                    out_zi.compress_type = zipfile.ZIP_STORED
                else:
                    out_zi.compress_type = info.compress_type
                write_zip_entry(zout, out_zi, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


TARGET_MAP = {
    JAR_ECOLOGICS: "ecologics",
    JAR_FF: "friendsandfoes",
    JAR_NATURALIST: "naturalist",
    JAR_MOWZIE: "mowziesmobs",
    JAR_ABNORMALS: "abnormals",
    JAR_ARPHEX: "arphex",
}


def run_on_target(target_path: Path, check_only: bool) -> int:
    if target_path.is_file():
        if target_path.name not in TARGET_MAP:
            print(f"ERROR: unsupported jar {target_path.name}", file=sys.stderr)
            return 2
        pairs = [(target_path.name, target_path)]
    elif target_path.is_dir():
        pairs = []
        for jn in ALL_JARS:
            jp = target_path / jn
            if not jp.is_file():
                print(f"ERROR: missing jar in directory: {jp}", file=sys.stderr)
                return 2
            pairs.append((jn, jp))
    else:
        print(f"ERROR: path not found: {target_path}", file=sys.stderr)
        return 2

    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()

    total_pending = 0
    with tempfile.TemporaryDirectory(prefix="s50_jar15_") as td:
        tdir = Path(td)
        src = tdir / "PatchS50Jar15.java"
        src.write_text(JAVA_TRANSFORMER, encoding="utf-8")
        subprocess.run([javac, "-encoding", "UTF-8", "-cp", asm_cp, str(src)], check=True)

        for jn, jp in pairs:
            tag = TARGET_MAP[jn]
            json_repls, deletes = _check_json_updates(jn, jp)
            out_dir = tdir / f"out_{tag}"
            out_dir.mkdir(exist_ok=True)
            cmd = [
                java, "-Xmx2G", "-cp", f"{tdir}{os.pathsep}{asm_cp}",
                "PatchS50Jar15", tag, "check" if check_only else "apply", str(jp),
            ]
            if not check_only:
                cmd.append(str(out_dir))
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
            if proc.returncode != 0:
                print(f"ERROR transforming {jn}:\n{proc.stdout}\n{proc.stderr}", file=sys.stderr)
                return 2

            asm_pending = 0
            for ln in proc.stdout.splitlines():
                if ln.startswith("STATS "):
                    print(f"  {ln}")
                elif ln.startswith(f"RESULT {tag} "):
                    for tok in ln.split():
                        if tok.startswith("pending="):
                            asm_pending = int(tok.split("=", 1)[1])

            res_pending = len(json_repls) + len(deletes)
            jar_pending = asm_pending + res_pending
            total_pending += jar_pending

            if check_only:
                status = "APPLIED" if jar_pending == 0 else f"PENDING(asm={asm_pending}, res={res_pending})"
                print(f"CHECK {jn}: {status}")
            else:
                class_repls: dict[str, bytes] = {}
                manifest = out_dir / "manifest.txt"
                if manifest.is_file():
                    for ln in manifest.read_text(encoding="utf-8").splitlines():
                        if not ln.strip():
                            continue
                        entry_name, bin_name = ln.split("\t", 1)
                        class_repls[entry_name] = (out_dir / bin_name).read_bytes()
                all_repls = {**json_repls, **class_repls}
                if all_repls or deletes:
                    _rewrite_jar(jp, all_repls, deletes)
                    print(
                        f"APPLY {jn}: PATCHED (classes={len(class_repls)}, "
                        f"resources={len(json_repls)}, deleted={len(deletes)})"
                    )
                else:
                    print(f"APPLY {jn}: ALREADY_APPLIED")

    if check_only:
        return 0 if total_pending == 0 else 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="OalgoCraft MC 26.4 Slice JAR-15 bytecode & asset patcher.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", metavar="PATH", help="Check if patches are applied to a mods dir or single JAR")
    mode.add_argument("--apply", metavar="PATH", help="Apply patches in place (idempotent) to a mods dir or single JAR")
    args = parser.parse_args()
    if args.check:
        return run_on_target(Path(args.check), check_only=True)
    return run_on_target(Path(args.apply), check_only=False)


if __name__ == "__main__":
    raise SystemExit(main())
