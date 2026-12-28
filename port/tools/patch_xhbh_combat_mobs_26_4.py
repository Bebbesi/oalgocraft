#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for XH-BH Combat, Mobs, Bosses & Gravestone/Curios (MC 26.4).

Patches 9 JARs (45 classes, 62 bytecode-verified bug sites; zero COMPUTE_FRAMES):

  1. QoL-Bundle-26.4.jar (3 classes, 3 sites):
     - P0 gravestone item-loss bug on MC 26.4 (`LevelChunk.setBlockState` removes the BlockEntity
       BEFORE `affectNeighborsAfterRemoval`, so `GraveStoneBlock#affectNeighborsAfterRemoval` always
       sees `getBlockEntity(pos) == null` whenever `breakPickup == false` or a grave is removed
       without `sortItems`):
       * `de/maxhenkel/gravestone/tileentity/GraveStoneTileEntity`: add MC 26.4
         `preRemoveSideEffects(BlockPos, BlockState)V` dropping remaining `death.getAllItems()` and
         calling `clearContent()` (zero duplication when `sortItems` already emptied the grave).
     - P1 MC 26.4 unbridged override:
       * `com/serilum/collective_common_neoforge/fakeplayer/FakePlayer`: bridge
         `isInvulnerableTo(ServerLevel, DamageSource)Z` -> `isInvulnerableTo(DamageSource)Z`.
     - P1 Holder identity (`!=`):
       * `com/direwolf20/buildinggadgets2/util/ItemStackKey#equals(Object)Z` (1 site).

  2. Curios-Suite-26.4.jar (1 class, 1 site):
     - P1 Holder identity (`!=`):
       * `artifacts/component/ability/EquipmentAttributeModifier#onAttributeUpdated(LivingEntity)V`:
         compares `Holder<Attribute>` against `Attributes.MAX_HEALTH` with `if_acmpne`.

  3. BetterCombat-Suite-26.4.jar (2 classes, 2 sites):
     - P1 offhand swap corruption on exception:
       * `net/bettercombat/logic/PlayerAttackHelper#swapHandAttributes(Player, boolean, Runnable)V`:
         wrap `Runnable.run()` in `try/finally` so mainHand/offHand stacks and offhand attributes
         are always restored even if an attack listener throws.
     - P1 leaked transient `TEMPORARY_ATTACK` attribute modifier & stuck `comboCount`:
       * `net/bettercombat/network/ServerNetwork#lambda$handleAttackRequest$2`: route early invalid-entity
         `return` to cleanup block removing `damageModifierMap` and resetting `comboCount = -1`.

  4. AlexsCaves-Suite-26.4.jar (7 classes, 10 sites):
     - P0 null-level NPE on chunk unload / removal:
       * `HologramProjectorBlockEntity#setRemoved()V`: guard `this.level.playSound(...)` with `if (this.level != null)`.
     - P1 client/unload ghost slime split:
       * `FerrouslimeEntity#remove(Entity$RemovalReason)V`: require `!level().isClientSide() && reason == KILLED`.
     - P1 unguarded `(ServerLevel)` casts:
       * `TephraEntity#getArcingTowards()Entity` & `WaterBoltEntity#getArcingTowards()Entity`:
         guard with `instanceof ServerLevel` (return `null` on client).
     - P1 MC 26.4 unbridged override (waterlogging):
       * `DinosaurChopBlock`: bridge `canPlaceLiquid(LivingEntity, BlockGetter, BlockPos, BlockState, FluidState)Z`.
     - P1 Holder identity (`==`):
       * `NaturalSpawnerMixin#getCaveCreatureSpawnPos` (1 site, inline `Holder.is(Holder)`).
       * `CaveMapRenderer#isBorderBiome` (4 sites, NPE-safe `oalgo$holderEq`).

  5. AlexsMobs-Suite-26.4.jar (7 classes, 8 sites):
     - P1 MC 26.4 / NeoForge 26.4 unbridged overrides:
       * `EntityBaldEagle`, `EntityTiger`: bridge `awardKillScore(Entity, DamageSource)V`.
       * `ItemTendonWhip`: bridge `canPerformAction(ItemInstance, ItemAbility)Z` (blocks `SWORD_SWEEP`).
       * `EntityFly`: bridge `jumpInLiquid(List)V`.
       * `EntityCaiman`, `EntityRainFrog`: bridge `calculateEntityAnimation(boolean)V`.
     - P1 Holder identity (`!=`):
       * `AMCompat#lambda$armorOf$0` & `lambda$attackDamageOf$0` (2 sites).

  6. Cataclysm-Suite-26.4.jar (2 classes, 2 sites):
     - P0/P1 client `ClassCastException` on projectile block hit:
       * `Ender_Guardian_Bullet_Entity#onHitBlock(BlockHitResult)V`: guard `(ServerLevel)` cast with `instanceof ServerLevel`.
     - P1 MC 26.4 unbridged override:
       * `The_Incinerator`: bridge `isCorrectToolForDrops(ItemStack, BlockState)Z`.

  7. IceAndFire-Suite-26.4.jar (3 classes, 5 sites):
     - P1 sunburn / daytime light-layer bug:
       * `EntityGhost#isGhostSunBurnTick()Z`: calls `level.getBrightness(LightLayer.BLOCK, blockPosition())`
         (torch light!) instead of `this.getLightLevelDependentMagicValue()`, so ghosts ignore sunlight!
     - P1 Holder identity (`==`):
       * `EntityDreadScuttler#canBeAffected` (1), `EntityGhost#canBeAffected` (2), `EntityHydra#canBeAffected` (1).

  8. goety-3.2.3.jar (19 classes, 30 sites):
     - P1 MC 26.4 / Curios 26.4 unbridged overrides:
       * `WitherSkeletonServant`: bridge `populateDefaultEquipmentEnchantments(ServerLevelAccessor, RandomSource, DifficultyInstance)V`.
       * `PithosBlockEntity`: bridge `startOpen(ContainerUser)V` & `stopOpen(ContainerUser)V`.
       * `MagicCrownItem`: bridge Curios `ICurioItem#isEnderMask(SlotContext, Enderman, ItemStack)Z`.
     - P1 unguarded `(ServerLevel)` cast:
       * `AbstractEnderling#hurtWithCleanWater`: guard `(ServerLevel)` with `instanceof ServerLevel`.
     - P1 Holder identity (`==` / `!=`) across 16 classes (24 sites):
       * `Apostle#getArrow` (4), `Wartling#canBeAffected` (1), `SignalerServant#getAttributeValue` (1),
         `AbstractEnderling#hurtWithCleanWater` (1), `ThrownBrew#onHit` & `onHitBlock` (2),
         `AcidPool#addAdditionalSaveData` & `updateColor` (2),
         `AlliedEffectCloud#addAdditionalSaveData` & `updateColor` (2),
         `EffectBlastTrap#addAdditionalSaveData` & `updateColor` (2),
         `BrewCauldronBlock#useItemOn` (1), `BrewCauldronBlockEntity#getTargetLevel` (1),
         `WitchRobeInventory#isWaterOrEmpty` (3), `ItemEvents#PlayerInteractBlockEvents` (1),
         `Heretic$1#handleGameEvent` (1), `HereticServant$1#handleGameEvent` (1),
         `Prisoner#setVillagerData` (1), `ZombieVillagerServant#setVillagerData` (1).

  9. pointblank-neoforge-26.4-2.2.0.jar (1 class, 1 site):
     - P1 MC 26.4 unbridged override:
       * `SlowProjectile`: bridge `readAdditionalSaveData(ValueInput)V` calling `this.discard()`.

Usage:
  py port/tools/patch_xhbh_combat_mobs_26_4.py --check <mods_dir>
  py port/tools/patch_xhbh_combat_mobs_26_4.py --apply <mods_dir>
  py port/tools/patch_xhbh_combat_mobs_26_4.py --self-test <mods_dir>
"""
from __future__ import annotations

import argparse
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

QOL_JAR = "QoL-Bundle-26.4.jar"
CURIOS_JAR = "Curios-Suite-26.4.jar"
BC_JAR = "BetterCombat-Suite-26.4.jar"
AC_JAR = "AlexsCaves-Suite-26.4.jar"
AM_JAR = "AlexsMobs-Suite-26.4.jar"
CAT_JAR = "Cataclysm-Suite-26.4.jar"
IAF_JAR = "IceAndFire-Suite-26.4.jar"
GOETY_JAR = "goety-3.2.3.jar"
PB_JAR = "pointblank-neoforge-26.4-2.2.0.jar"


JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchXhbhCombatMobs {
    static final String HOLDER = "net/minecraft/core/Holder";
    static final String HOLDER_EQ_NAME = "oalgo$holderEq";
    static final String HOLDER_EQ_DESC = "(Ljava/lang/Object;Ljava/lang/Object;)Z";

    static class ExactTypeInterpreter extends BasicInterpreter {
        ExactTypeInterpreter() { super(Opcodes.ASM9); }

        @Override
        public BasicValue newValue(Type type) {
            if (type == null) return BasicValue.UNINITIALIZED_VALUE;
            if (type.getSort() == Type.OBJECT || type.getSort() == Type.ARRAY) {
                return new BasicValue(type);
            }
            return super.newValue(type);
        }

        @Override
        public BasicValue merge(BasicValue v1, BasicValue v2) {
            if (v1.equals(v2)) return v1;
            if (v1 == BasicValue.UNINITIALIZED_VALUE || v2 == BasicValue.UNINITIALIZED_VALUE) {
                return BasicValue.UNINITIALIZED_VALUE;
            }
            if (v1.isReference() && v2.isReference()) {
                return BasicValue.REFERENCE_VALUE;
            }
            return super.merge(v1, v2);
        }
    }

    static boolean isHolderType(BasicValue v) {
        if (v == null || v.getType() == null || v.getType().getSort() != Type.OBJECT) return false;
        String n = v.getType().getInternalName();
        return n.equals(HOLDER)
            || n.equals("net/minecraft/core/Holder$Reference")
            || n.equals("net/minecraft/core/Holder$Direct")
            || n.equals("net/neoforged/neoforge/registries/DeferredHolder")
            || n.equals("net/neoforged/neoforge/registries/DeferredItem")
            || n.equals("net/neoforged/neoforge/registries/DeferredBlock");
    }

    static void verifyBytes(String label, byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(new CheckClassAdapter(cn, true), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : cn.methods) {
            if (m.instructions == null || m.instructions.size() == 0) continue;
            try {
                analyzer.analyze(cn.name, m);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException(
                    "BasicVerifier failed on " + label + "#" + m.name + m.desc + ": " + ex.getMessage(), ex
                );
            }
        }
    }

    static byte[] writeClass(ClassNode cn, String label) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyBytes(label, out);
        return out;
    }

    static MethodNode findMethod(ClassNode cn, String nameDesc) {
        for (MethodNode m : cn.methods) {
            if ((m.name + m.desc).equals(nameDesc)) return m;
        }
        return null;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return true;
        }
        return false;
    }

    static void ensureHolderEqHelper(ClassNode cn) {
        if (hasMethod(cn, HOLDER_EQ_NAME, HOLDER_EQ_DESC)) return;
        MethodNode m = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            HOLDER_EQ_NAME,
            HOLDER_EQ_DESC,
            null,
            null
        );
        LabelNode lNotSame = new LabelNode();
        LabelNode lFalse = new LabelNode();
        InsnList il = m.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lNotSame));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lNotSame);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/lang/Object", "java/lang/Object"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, HOLDER));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, HOLDER));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "is", "(Lnet/minecraft/core/Holder;)Z", true));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lFalse);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/lang/Object", "java/lang/Object"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(m);
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode p = n.getPrevious();
        while (p != null && (p.getOpcode() < 0)) p = p.getPrevious();
        return p;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode p = n.getNext();
        while (p != null && (p.getOpcode() < 0)) p = p.getNext();
        return p;
    }

    // 1. GraveStoneTileEntity#preRemoveSideEffects(BlockPos, BlockState)V
    static int[] opGravePreRemove(ClassNode cn, String label, boolean checkOnly) {
        String mName = "preRemoveSideEffects";
        String mDesc = "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)V";
        if (hasMethod(cn, mName, mDesc)) {
            return new int[]{0, 1};
        }
        if (!checkOnly) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, mName, mDesc, null, null);
            LabelNode lLoop = new LabelNode();
            LabelNode lDone = new LabelNode();
            LabelNode lRet = new LabelNode();
            InsnList il = m.instructions;
            String self = cn.name;
            String be = "net/minecraft/world/level/block/entity/BlockEntity";
            String death = "de/maxhenkel/gravestone/corelib/death/Death";

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, be, "level", "Lnet/minecraft/world/level/Level;"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, be, "level", "Lnet/minecraft/world/level/Level;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRet));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, self, "death", "L" + death + ";"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, self, "death", "L" + death + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, death, "getAllItems", "()Lnet/minecraft/core/NonNullList;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "iterator", "()Ljava/util/Iterator;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            il.add(lLoop);
            il.add(new FrameNode(
                Opcodes.F_NEW, 4,
                new Object[]{self, "net/minecraft/core/BlockPos", "net/minecraft/world/level/block/state/BlockState", "java/util/Iterator"},
                0, new Object[]{}
            ));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));

            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));

            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lLoop));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, be, "level", "Lnet/minecraft/world/level/Level;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new LdcInsnNode(0.5d));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new LdcInsnNode(0.5d));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new LdcInsnNode(0.5d));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, "net/minecraft/world/Containers", "dropItemStack",
                "(Lnet/minecraft/world/level/Level;DDDLnet/minecraft/world/item/ItemStack;)V", false
            ));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lDone);
            il.add(new FrameNode(
                Opcodes.F_NEW, 3,
                new Object[]{self, "net/minecraft/core/BlockPos", "net/minecraft/world/level/block/state/BlockState"},
                0, new Object[]{}
            ));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, self, "clearContent", "()V", false));

            il.add(lRet);
            il.add(new FrameNode(
                Opcodes.F_NEW, 3,
                new Object[]{self, "net/minecraft/core/BlockPos", "net/minecraft/world/level/block/state/BlockState"},
                0, new Object[]{}
            ));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }
        return new int[]{1, 0};
    }

    // 3. Holder reference identity (IF_ACMPEQ / IF_ACMPNE) -> oalgo$holderEq or inline Holder.is(Holder)
    static int[] opHolderCmp(ClassNode cn, String label, Set<String> methods, int expected, boolean inlineMixin, boolean checkOnly) throws Exception {
        int pending = 0;
        int already = 0;
        Analyzer<BasicValue> exactAnalyzer = new Analyzer<>(new ExactTypeInterpreter());
        boolean needHelper = false;
        for (MethodNode m : cn.methods) {
            if (!methods.contains(m.name + m.desc)) continue;
            Frame<BasicValue>[] frames = exactAnalyzer.analyze(cn.name, m);
            AbstractInsnNode[] insns = m.instructions.toArray();
            List<JumpInsnNode> toPatch = new ArrayList<>();
            for (int i = 0; i < insns.length; i++) {
                AbstractInsnNode insn = insns[i];
                int op = insn.getOpcode();
                if ((op == Opcodes.IF_ACMPEQ || op == Opcodes.IF_ACMPNE) && frames[i] != null) {
                    int sz = frames[i].getStackSize();
                    if (sz >= 2) {
                        BasicValue v1 = frames[i].getStack(sz - 2);
                        BasicValue v2 = frames[i].getStack(sz - 1);
                        if (isHolderType(v1) || isHolderType(v2)) {
                            toPatch.add((JumpInsnNode) insn);
                        }
                    }
                } else if (insn instanceof MethodInsnNode mi) {
                    if (!inlineMixin
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && mi.owner.equals(cn.name)
                        && mi.name.equals(HOLDER_EQ_NAME)
                        && mi.desc.equals(HOLDER_EQ_DESC)) {
                        already++;
                    } else if (inlineMixin
                        && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                        && mi.owner.equals(HOLDER)
                        && mi.name.equals("is")
                        && mi.desc.equals("(Lnet/minecraft/core/Holder;)Z")) {
                        already++;
                    }
                }
            }
            pending += toPatch.size();
            if (!checkOnly && !toPatch.isEmpty()) {
                for (JumpInsnNode ji : toPatch) {
                    int newJump = (ji.getOpcode() == Opcodes.IF_ACMPEQ) ? Opcodes.IFNE : Opcodes.IFEQ;
                    if (inlineMixin) {
                        m.instructions.insertBefore(ji, new MethodInsnNode(
                            Opcodes.INVOKEINTERFACE, HOLDER, "is", "(Lnet/minecraft/core/Holder;)Z", true
                        ));
                    } else {
                        needHelper = true;
                        m.instructions.insertBefore(ji, new MethodInsnNode(
                            Opcodes.INVOKESTATIC, cn.name, HOLDER_EQ_NAME, HOLDER_EQ_DESC, false
                        ));
                    }
                    ji.setOpcode(newJump);
                }
            }
        }
        if (needHelper && !checkOnly) {
            ensureHolderEqHelper(cn);
        }
        if (pending + already != expected) {
            throw new IllegalStateException(
                "HOLDER_CMP mismatch in " + label + ": pending=" + pending + " already=" + already + " expected=" + expected
            );
        }
        return new int[]{pending, already};
    }

    // 4. HologramProjectorBlockEntity#setRemoved()V: guard this.level.playSound(...) with if (this.level != null)
    static int[] opHologramSetRemoved(ClassNode cn, String label, boolean checkOnly) {
        MethodNode m = findMethod(cn, "setRemoved()V");
        if (m == null) throw new IllegalStateException("Missing setRemoved()V in " + label);
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n.getOpcode() == Opcodes.IFNULL) {
                return new int[]{0, 1};
            }
        }
        AbstractInsnNode getLevel = null;
        AbstractInsnNode superCall = null;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof FieldInsnNode fi
                && fi.getOpcode() == Opcodes.GETFIELD
                && fi.name.equals("level")
                && fi.desc.equals("Lnet/minecraft/world/level/Level;")) {
                getLevel = fi;
            }
            if (n instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKESPECIAL
                && mi.name.equals("setRemoved")
                && mi.desc.equals("()V")) {
                superCall = mi;
            }
        }
        if (getLevel == null || superCall == null) {
            throw new IllegalStateException("Unexpected setRemoved()V bytecode in " + label);
        }
        AbstractInsnNode aloadBeforeLevel = prevReal(getLevel);
        AbstractInsnNode aloadBeforeSuper = prevReal(superCall);
        if (aloadBeforeLevel == null || aloadBeforeLevel.getOpcode() != Opcodes.ALOAD
            || aloadBeforeSuper == null || aloadBeforeSuper.getOpcode() != Opcodes.ALOAD) {
            throw new IllegalStateException("Unexpected ALOAD layout in " + label);
        }
        if (!checkOnly) {
            LabelNode lSuper = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(
                Opcodes.GETFIELD, ((FieldInsnNode) getLevel).owner, "level", "Lnet/minecraft/world/level/Level;"
            ));
            guard.add(new JumpInsnNode(Opcodes.IFNULL, lSuper));
            m.instructions.insertBefore(aloadBeforeLevel, guard);

            InsnList target = new InsnList();
            target.add(lSuper);
            target.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
            m.instructions.insertBefore(aloadBeforeSuper, target);
        }
        return new int[]{1, 0};
    }

    // 5. FerrouslimeEntity#remove(RemovalReason)V: guard split with !level().isClientSide() && reason == KILLED
    static int[] opFerroRemove(ClassNode cn, String label, boolean checkOnly) {
        MethodNode m = findMethod(cn, "remove(Lnet/minecraft/world/entity/Entity$RemovalReason;)V");
        if (m == null) throw new IllegalStateException("Missing remove(RemovalReason)V in " + label);
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof FieldInsnNode fi
                && fi.getOpcode() == Opcodes.GETSTATIC
                && fi.owner.equals("net/minecraft/world/entity/Entity$RemovalReason")
                && fi.name.equals("KILLED")) {
                return new int[]{0, 1};
            }
        }
        MethodInsnNode getHead = null;
        JumpInsnNode ifLt = null;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getHeadCount") && mi.desc.equals("()I")) {
                getHead = mi;
                AbstractInsnNode n1 = nextReal(mi);
                AbstractInsnNode n2 = (n1 != null) ? nextReal(n1) : null;
                if (n2 instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPLT) {
                    ifLt = ji;
                }
                break;
            }
        }
        if (getHead == null || ifLt == null) {
            throw new IllegalStateException("Unexpected remove(RemovalReason)V layout in " + label);
        }
        AbstractInsnNode aloadBeforeHead = prevReal(getHead);
        if (aloadBeforeHead == null || aloadBeforeHead.getOpcode() != Opcodes.ALOAD) {
            throw new IllegalStateException("Missing ALOAD before getHeadCount in " + label);
        }
        if (!checkOnly) {
            LabelNode lSkip = ifLt.label;
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "level", "()Lnet/minecraft/world/level/Level;", false));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFNE, lSkip));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
            guard.add(new FieldInsnNode(
                Opcodes.GETSTATIC, "net/minecraft/world/entity/Entity$RemovalReason", "KILLED",
                "Lnet/minecraft/world/entity/Entity$RemovalReason;"
            ));
            guard.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lSkip));
            m.instructions.insertBefore(aloadBeforeHead, guard);
        }
        return new int[]{1, 0};
    }

    // 6. TephraEntity & WaterBoltEntity getArcingTowards()Entity: guard (ServerLevel) level()
    static int[] opGetArcingSl(ClassNode cn, String label, boolean checkOnly) {
        MethodNode m = findMethod(cn, "getArcingTowards()Lnet/minecraft/world/entity/Entity;");
        if (m == null) throw new IllegalStateException("Missing getArcingTowards() in " + label);
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF
                && ti.desc.equals("net/minecraft/server/level/ServerLevel")) {
                return new int[]{0, 1};
            }
        }
        TypeInsnNode cast = null;
        JumpInsnNode gotoRet = null;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.GOTO) {
                gotoRet = ji;
            }
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST
                && ti.desc.equals("net/minecraft/server/level/ServerLevel")) {
                cast = ti;
            }
        }
        if (cast == null || gotoRet == null) {
            throw new IllegalStateException("Unexpected getArcingTowards() layout in " + label);
        }
        if (!checkOnly) {
            LabelNode lIsSl = new LabelNode();
            LabelNode lRet = gotoRet.label;
            InsnList guard = new InsnList();
            guard.add(new InsnNode(Opcodes.DUP));
            guard.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerLevel"));
            guard.add(new JumpInsnNode(Opcodes.IFNE, lIsSl));
            guard.add(new InsnNode(Opcodes.POP));
            guard.add(new InsnNode(Opcodes.ACONST_NULL));
            guard.add(new JumpInsnNode(Opcodes.GOTO, lRet));
            guard.add(lIsSl);
            guard.add(new FrameNode(
                Opcodes.F_NEW, 2,
                new Object[]{cn.name, "java/util/UUID"},
                1, new Object[]{"net/minecraft/world/level/Level"}
            ));
            m.instructions.insertBefore(cast, guard);
        }
        return new int[]{1, 0};
    }

    // 7. Ender_Guardian_Bullet_Entity#onHitBlock(BlockHitResult)V: guard (ServerLevel) sendParticles
    static int[] opEnderBulletHit(ClassNode cn, String label, boolean checkOnly) {
        MethodNode m = findMethod(cn, "onHitBlock(Lnet/minecraft/world/phys/BlockHitResult;)V");
        if (m == null) throw new IllegalStateException("Missing onHitBlock in " + label);
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF
                && ti.desc.equals("net/minecraft/server/level/ServerLevel")) {
                return new int[]{0, 1};
            }
        }
        TypeInsnNode cast = null;
        MethodInsnNode sendP = null;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST
                && ti.desc.equals("net/minecraft/server/level/ServerLevel")) {
                cast = ti;
            }
            if (n instanceof MethodInsnNode mi && mi.name.equals("sendParticles")) {
                sendP = mi;
            }
        }
        if (cast == null || sendP == null) {
            throw new IllegalStateException("Unexpected onHitBlock layout in " + label);
        }
        AbstractInsnNode getLevel = prevReal(cast);
        AbstractInsnNode aload0 = (getLevel != null) ? prevReal(getLevel) : null;
        AbstractInsnNode popAfterSend = nextReal(sendP);
        if (aload0 == null || aload0.getOpcode() != Opcodes.ALOAD
            || popAfterSend == null || popAfterSend.getOpcode() != Opcodes.POP) {
            throw new IllegalStateException("Unexpected onHitBlock surrounding insns in " + label);
        }
        if (!checkOnly) {
            LabelNode lAfterParticles = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "level", "()Lnet/minecraft/world/level/Level;", false));
            guard.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerLevel"));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, lAfterParticles));
            m.instructions.insertBefore(aload0, guard);

            InsnList after = new InsnList();
            after.add(lAfterParticles);
            after.add(new FrameNode(
                Opcodes.F_NEW, 2,
                new Object[]{cn.name, "net/minecraft/world/phys/BlockHitResult"},
                0, new Object[]{}
            ));
            m.instructions.insert(popAfterSend, after);
        }
        return new int[]{1, 0};
    }

    // 8. AbstractEnderling#hurtWithCleanWater: guard (ServerLevel) level() with instanceof ServerLevel
    static int[] opEnderlingSl(ClassNode cn, String label, boolean checkOnly) {
        String md = "hurtWithCleanWater(Lnet/minecraft/world/damagesource/DamageSource;Lnet/minecraft/world/entity/projectile/throwableitemprojectile/ThrownSplashPotion;F)Z";
        MethodNode m = findMethod(cn, md);
        if (m == null) throw new IllegalStateException("Missing hurtWithCleanWater in " + label);
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF
                && ti.desc.equals("net/minecraft/server/level/ServerLevel")) {
                return new int[]{0, 1};
            }
        }
        JumpInsnNode ifEqFlag = null;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 7) {
                AbstractInsnNode nx = nextReal(vi);
                if (nx instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    ifEqFlag = ji;
                    break;
                }
            }
        }
        if (ifEqFlag == null) {
            throw new IllegalStateException("Unexpected hurtWithCleanWater layout in " + label);
        }
        if (!checkOnly) {
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "level", "()Lnet/minecraft/world/level/Level;", false));
            guard.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerLevel"));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, ifEqFlag.label));
            m.instructions.insert(ifEqFlag, guard);
        }
        return new int[]{1, 0};
    }

    // 9. IceAndFire EntityGhost#isGhostSunBurnTick()Z: LightLayer.BLOCK -> getLightLevelDependentMagicValue()F
    static int[] opGhostSunburn(ClassNode cn, String label, boolean checkOnly) {
        MethodNode m = findMethod(cn, "isGhostSunBurnTick()Z");
        if (m == null) throw new IllegalStateException("Missing isGhostSunBurnTick()Z in " + label);
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getLightLevelDependentMagicValue") && mi.desc.equals("()F")) {
                return new int[]{0, 1};
            }
        }
        FieldInsnNode lightBlock = null;
        MethodInsnNode getBright = null;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof FieldInsnNode fi
                && fi.getOpcode() == Opcodes.GETSTATIC
                && fi.owner.equals("net/minecraft/world/level/LightLayer")
                && fi.name.equals("BLOCK")) {
                lightBlock = fi;
            }
            if (n instanceof MethodInsnNode mi
                && mi.name.equals("getBrightness")
                && mi.desc.equals("(Lnet/minecraft/world/level/LightLayer;Lnet/minecraft/core/BlockPos;)I")) {
                getBright = mi;
            }
        }
        if (lightBlock == null || getBright == null) {
            throw new IllegalStateException("Unexpected isGhostSunBurnTick()Z bytecode in " + label);
        }
        // Sequence: aload_0; invokevirtual level(); getstatic LightLayer.BLOCK; aload_0; invokevirtual blockPosition(); invokevirtual getBrightness; i2f
        AbstractInsnNode invLevel = prevReal(lightBlock);
        AbstractInsnNode aloadStart = (invLevel != null) ? prevReal(invLevel) : null;
        AbstractInsnNode i2f = nextReal(getBright);
        if (invLevel == null || aloadStart == null || aloadStart.getOpcode() != Opcodes.ALOAD
            || i2f == null || i2f.getOpcode() != Opcodes.I2F) {
            throw new IllegalStateException("Unexpected getBrightness sequence in " + label);
        }
        if (!checkOnly) {
            InsnList rep = new InsnList();
            rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getLightLevelDependentMagicValue", "()F", false));
            m.instructions.insertBefore(aloadStart, rep);
            // Remove from aloadStart through i2f inclusive
            AbstractInsnNode cur = aloadStart;
            while (cur != null) {
                AbstractInsnNode nxt = cur.getNext();
                m.instructions.remove(cur);
                if (cur == i2f) break;
                cur = nxt;
            }
        }
        return new int[]{1, 0};
    }

    // 10. BetterCombat PlayerAttackHelper#swapHandAttributes: wrap Runnable.run() in try/finally
    static int[] opBcSwapFinally(ClassNode cn, String label, boolean checkOnly) {
        String md = "swapHandAttributes(Lnet/minecraft/world/entity/player/Player;ZLjava/lang/Runnable;)V";
        MethodNode m = findMethod(cn, md);
        if (m == null) throw new IllegalStateException("Missing swapHandAttributes in " + label);
        if (m.tryCatchBlocks != null && m.tryCatchBlocks.size() >= 3) {
            return new int[]{0, 1};
        }
        MethodInsnNode runCall = null;
        AbstractInsnNode[] insns = m.instructions.toArray();
        // Find the second Runnable.run() (inside synchronized block, after setOffHandSlotStack)
        int runCount = 0;
        for (AbstractInsnNode n : insns) {
            if (n instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                && mi.owner.equals("java/lang/Runnable")
                && mi.name.equals("run")
                && mi.desc.equals("()V")) {
                runCount++;
                if (runCount == 2) {
                    runCall = mi;
                    break;
                }
            }
        }
        JumpInsnNode gotoExit = null;
        for (AbstractInsnNode n : insns) {
            if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.GOTO) {
                gotoExit = ji;
            }
        }
        if (runCall == null || gotoExit == null) {
            throw new IllegalStateException("Unexpected swapHandAttributes layout in " + label);
        }
        AbstractInsnNode aloadRun = prevReal(runCall);
        if (aloadRun == null || aloadRun.getOpcode() != Opcodes.ALOAD) {
            throw new IllegalStateException("Missing ALOAD before Runnable.run() in " + label);
        }
        if (!checkOnly) {
            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatchRun = new LabelNode();

            m.instructions.insertBefore(aloadRun, lTryStart);
            m.instructions.insert(runCall, lTryEnd);

            InsnList handler = new InsnList();
            handler.add(lCatchRun);
            handler.add(new FrameNode(
                Opcodes.F_NEW, 7,
                new Object[]{
                    "net/minecraft/world/entity/player/Player",
                    Opcodes.INTEGER,
                    "java/lang/Runnable",
                    "net/minecraft/world/entity/player/Player",
                    "net/minecraft/world/entity/player/Inventory",
                    "net/minecraft/world/item/ItemStack",
                    "net/minecraft/world/item/ItemStack"
                },
                1, new Object[]{"java/lang/Throwable"}
            ));
            handler.add(new VarInsnNode(Opcodes.ASTORE, 7));
            handler.add(new VarInsnNode(Opcodes.ALOAD, 4));
            handler.add(new VarInsnNode(Opcodes.ALOAD, 5));
            handler.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Inventory", "setSelectedItem",
                "(Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/world/item/ItemStack;", false
            ));
            handler.add(new InsnNode(Opcodes.POP));
            handler.add(new VarInsnNode(Opcodes.ALOAD, 0));
            handler.add(new VarInsnNode(Opcodes.ALOAD, 6));
            handler.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, "net/bettercombat/logic/InventoryUtil", "setOffHandSlotStack",
                "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/item/ItemStack;)V", false
            ));
            handler.add(new VarInsnNode(Opcodes.ALOAD, 0));
            handler.add(new InsnNode(Opcodes.ICONST_0));
            handler.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, cn.name, "setAttributesForOffHandAttack",
                "(Lnet/minecraft/world/entity/player/Player;Z)V", false
            ));
            handler.add(new VarInsnNode(Opcodes.ALOAD, 3));
            handler.add(new InsnNode(Opcodes.MONITOREXIT));
            handler.add(new VarInsnNode(Opcodes.ALOAD, 7));
            handler.add(new InsnNode(Opcodes.ATHROW));

            m.instructions.add(handler);
            m.tryCatchBlocks.add(0, new TryCatchBlockNode(lTryStart, lTryEnd, lCatchRun, null));
        }
        return new int[]{1, 0};
    }

    // 11. BetterCombat ServerNetwork#lambda$handleAttackRequest$2: route early RETURN after disconnect to cleanup
    static int[] opBcAttackCleanup(ClassNode cn, String label, boolean checkOnly) {
        MethodNode m = null;
        for (MethodNode cand : cn.methods) {
            if (cand.name.equals("lambda$handleAttackRequest$2")) {
                m = cand;
                break;
            }
        }
        if (m == null) throw new IllegalStateException("Missing lambda$handleAttackRequest$2 in " + label);
        AbstractInsnNode[] insns = m.instructions.toArray();
        // Find LOGGER.warn("Player {} tried to attack an invalid entity", ...)
        AbstractInsnNode warnCall = null;
        for (AbstractInsnNode n : insns) {
            if (n instanceof LdcInsnNode ldc && "Player {} tried to attack an invalid entity".equals(ldc.cst)) {
                AbstractInsnNode c = n.getNext();
                while (c != null) {
                    if (c instanceof MethodInsnNode mi && mi.name.equals("warn")) {
                        warnCall = c;
                        break;
                    }
                    c = c.getNext();
                }
                break;
            }
        }
        if (warnCall == null) throw new IllegalStateException("Missing invalid-entity warn in " + label);
        AbstractInsnNode afterWarn = nextReal(warnCall);
        if (afterWarn == null) throw new IllegalStateException("Missing insn after warn in " + label);
        if (afterWarn.getOpcode() == Opcodes.GOTO) {
            return new int[]{0, 1};
        }
        if (afterWarn.getOpcode() != Opcodes.RETURN) {
            throw new IllegalStateException("Expected RETURN after warn in " + label + ", got op=" + afterWarn.getOpcode());
        }
        // Find cleanup label: LabelNode immediately preceding `aload 14; ifnull ...; removeAttributeModifiers`
        LabelNode cleanupLabel = null;
        for (AbstractInsnNode n : insns) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 14) {
                AbstractInsnNode nx = nextReal(vi);
                if (nx != null && nx.getOpcode() == Opcodes.IFNULL) {
                    // Walk backwards over FrameNode/LineNumberNode to find LabelNode
                    AbstractInsnNode p = vi.getPrevious();
                    while (p != null && !(p instanceof LabelNode) && p.getOpcode() < 0) {
                        p = p.getPrevious();
                    }
                    if (p instanceof LabelNode ln) {
                        cleanupLabel = ln;
                        break;
                    }
                }
            }
        }
        if (cleanupLabel == null) {
            throw new IllegalStateException("Could not find cleanup label before aload 14; ifnull in " + label);
        }
        if (!checkOnly) {
            m.instructions.set(afterWarn, new JumpInsnNode(Opcodes.GOTO, cleanupLabel));
        }
        return new int[]{1, 0};
    }

    // 11. Bridges
    static int[] opAwardKillBridge(ClassNode cn, String label, boolean checkOnly) {
        String name = "awardKillScore";
        String desc = "(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/damagesource/DamageSource;)V";
        String oldDesc = "(Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/damagesource/DamageSource;)V";
        if (hasMethod(cn, name, desc)) return new int[]{0, 1};
        if (!hasMethod(cn, name, oldDesc)) throw new IllegalStateException("Missing old awardKillScore in " + label);
        if (!checkOnly) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, name, desc, null, null);
            LabelNode lSuper = new LabelNode();
            InsnList il = m.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/LivingEntity"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lSuper));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/LivingEntity"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, name, oldDesc, false));
            il.add(new InsnNode(Opcodes.RETURN));
            il.add(lSuper);
            il.add(new FrameNode(
                Opcodes.F_NEW, 3,
                new Object[]{cn.name, "net/minecraft/world/entity/Entity", "net/minecraft/world/damagesource/DamageSource"},
                0, new Object[]{}
            ));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.superName, name, desc, false));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }
        return new int[]{1, 0};
    }

    static int[] opTendonActionBridge(ClassNode cn, String label, boolean checkOnly) {
        String name = "canPerformAction";
        String desc = "(Lnet/minecraft/world/item/ItemInstance;Lnet/neoforged/neoforge/common/ItemAbility;)Z";
        if (hasMethod(cn, name, desc)) return new int[]{0, 1};
        if (!checkOnly) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, name, desc, null, null);
            LabelNode lFalse = new LabelNode();
            InsnList il = m.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(
                Opcodes.GETSTATIC, "net/neoforged/neoforge/common/ItemAbilities", "SWORD_SWEEP",
                "Lnet/neoforged/neoforge/common/ItemAbility;"
            ));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.superName, name, desc, false));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lFalse);
            il.add(new FrameNode(
                Opcodes.F_NEW, 3,
                new Object[]{cn.name, "net/minecraft/world/item/ItemInstance", "net/neoforged/neoforge/common/ItemAbility"},
                0, new Object[]{}
            ));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }
        return new int[]{1, 0};
    }

    static int[] opFlyLiquidBridge(ClassNode cn, String label, boolean checkOnly) {
        String name = "jumpInLiquid";
        String desc = "(Ljava/util/List;)V";
        if (hasMethod(cn, name, desc)) return new int[]{0, 1};
        if (!checkOnly) {
            MethodNode m = new MethodNode(Opcodes.ACC_PROTECTED, name, desc, null, null);
            InsnList il = m.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getDeltaMovement", "()Lnet/minecraft/world/phys/Vec3;", false));
            il.add(new InsnNode(Opcodes.DCONST_0));
            il.add(new LdcInsnNode(0.01d));
            il.add(new InsnNode(Opcodes.DCONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/Vec3", "add", "(DDD)Lnet/minecraft/world/phys/Vec3;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "setDeltaMovement", "(Lnet/minecraft/world/phys/Vec3;)V", false));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }
        return new int[]{1, 0};
    }

    static int[] opCalcAnimBridge(ClassNode cn, String label, boolean checkOnly) {
        String name = "calculateEntityAnimation";
        String desc = "(Z)V";
        String oldDesc = "(Lnet/minecraft/world/entity/LivingEntity;Z)V";
        if (hasMethod(cn, name, desc)) return new int[]{0, 1};
        if (!hasMethod(cn, name, oldDesc)) throw new IllegalStateException("Missing old calculateEntityAnimation in " + label);
        if (!checkOnly) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, name, desc, null, null);
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, name, oldDesc, false));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }
        return new int[]{1, 0};
    }

    static int[] opChopLiquidBridge(ClassNode cn, String label, boolean checkOnly) {
        String name = "canPlaceLiquid";
        String desc = "(Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/material/FluidState;)Z";
        String oldDesc = "(Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/material/Fluid;)Z";
        if (hasMethod(cn, name, desc)) return new int[]{0, 1};
        if (!hasMethod(cn, name, oldDesc)) throw new IllegalStateException("Missing old canPlaceLiquid in " + label);
        if (!checkOnly) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, name, desc, null, null);
            InsnList il = m.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/material/FluidState", "getType", "()Lnet/minecraft/world/level/material/Fluid;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, name, oldDesc, false));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }
        return new int[]{1, 0};
    }

    static int[] opIncineratorToolBridge(ClassNode cn, String label, boolean checkOnly) {
        String name = "isCorrectToolForDrops";
        String desc = "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/level/block/state/BlockState;)Z";
        String oldDesc = "(Lnet/minecraft/world/level/block/state/BlockState;)Z";
        if (hasMethod(cn, name, desc)) return new int[]{0, 1};
        if (!hasMethod(cn, name, oldDesc)) throw new IllegalStateException("Missing old isCorrectToolForDrops in " + label);
        if (!checkOnly) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, name, desc, null, null);
            LabelNode lSuper = new LabelNode();
            InsnList il = m.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, name, oldDesc, false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lSuper));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lSuper);
            il.add(new FrameNode(
                Opcodes.F_NEW, 3,
                new Object[]{cn.name, "net/minecraft/world/item/ItemStack", "net/minecraft/world/level/block/state/BlockState"},
                0, new Object[]{}
            ));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.superName, name, desc, false));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }
        return new int[]{1, 0};
    }

    static int[] opInvulnBridge(ClassNode cn, String label, boolean checkOnly) {
        String name = "isInvulnerableTo";
        String desc = "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/damagesource/DamageSource;)Z";
        String oldDesc = "(Lnet/minecraft/world/damagesource/DamageSource;)Z";
        if (hasMethod(cn, name, desc)) return new int[]{0, 1};
        if (!hasMethod(cn, name, oldDesc)) throw new IllegalStateException("Missing old isInvulnerableTo in " + label);
        if (!checkOnly) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, name, desc, null, null);
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, name, oldDesc, false));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }
        return new int[]{1, 0};
    }

    static int[] opWitherEnchBridge(ClassNode cn, String label, boolean checkOnly) {
        String name = "populateDefaultEquipmentEnchantments";
        String desc = "(Lnet/minecraft/world/level/ServerLevelAccessor;Lnet/minecraft/util/RandomSource;Lnet/minecraft/world/DifficultyInstance;)V";
        if (hasMethod(cn, name, desc)) return new int[]{0, 1};
        if (!checkOnly) {
            MethodNode m = new MethodNode(Opcodes.ACC_PROTECTED, name, desc, null, null);
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }
        return new int[]{1, 0};
    }

    static int[] opPithosOpenBridge(ClassNode cn, String label, boolean checkOnly) {
        String desc = "(Lnet/minecraft/world/entity/ContainerUser;)V";
        String oldDesc = "(Lnet/minecraft/world/entity/player/Player;)V";
        int pending = 0, already = 0;
        for (String name : new String[]{"startOpen", "stopOpen"}) {
            if (hasMethod(cn, name, desc)) {
                already++;
            } else {
                if (!hasMethod(cn, name, oldDesc)) throw new IllegalStateException("Missing " + name + oldDesc + " in " + label);
                pending++;
                if (!checkOnly) {
                    MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, name, desc, null, null);
                    LabelNode lRet = new LabelNode();
                    InsnList il = m.instructions;
                    il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/player/Player"));
                    il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/player/Player"));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, name, oldDesc, false));
                    il.add(lRet);
                    il.add(new FrameNode(
                        Opcodes.F_NEW, 2,
                        new Object[]{cn.name, "net/minecraft/world/entity/ContainerUser"},
                        0, new Object[]{}
                    ));
                    il.add(new InsnNode(Opcodes.RETURN));
                    cn.methods.add(m);
                }
            }
        }
        return new int[]{pending, already};
    }

    static int[] opCrownEnderBridge(ClassNode cn, String label, boolean checkOnly) {
        String name = "isEnderMask";
        String desc = "(Ltop/theillusivec4/curios/api/SlotContext;Lnet/minecraft/world/entity/monster/Enderman;Lnet/minecraft/world/item/ItemStack;)Z";
        if (hasMethod(cn, name, desc)) return new int[]{0, 1};
        if (!checkOnly) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, name, desc, null, null);
            LabelNode lFalse = new LabelNode();
            InsnList il = m.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "spellType", "Lcom/Polarice3/Goety/api/magic/SpellType;"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/Polarice3/Goety/api/magic/SpellType", "VOID", "Lcom/Polarice3/Goety/api/magic/SpellType;"));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lFalse));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lFalse);
            il.add(new FrameNode(
                Opcodes.F_NEW, 4,
                new Object[]{
                    cn.name,
                    "top/theillusivec4/curios/api/SlotContext",
                    "net/minecraft/world/entity/monster/Enderman",
                    "net/minecraft/world/item/ItemStack"
                },
                0, new Object[]{}
            ));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }
        return new int[]{1, 0};
    }

    static int[] opSlowProjLoadBridge(ClassNode cn, String label, boolean checkOnly) {
        String name = "readAdditionalSaveData";
        String desc = "(Lnet/minecraft/world/level/storage/ValueInput;)V";
        if (hasMethod(cn, name, desc)) return new int[]{0, 1};
        if (!checkOnly) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, name, desc, null, null);
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "discard", "()V", false));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }
        return new int[]{1, 0};
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: PatchXhbhCombatMobs <manifest.tsv> <--check|--apply>");
            System.exit(2);
        }
        Path manifest = Paths.get(args[0]);
        boolean checkOnly = "--check".equals(args[1]);
        if (!checkOnly && !"--apply".equals(args[1])) {
            System.err.println("Invalid mode: " + args[1]);
            System.exit(2);
        }

        // Group ops by inPath so multi-op classes are read, transformed, verified, and written once!
        class ClassBundle {
            String label;
            Path inPath;
            Path outPath;
            List<String[]> ops = new ArrayList<>();
        }
        Map<String, ClassBundle> bundles = new LinkedHashMap<>();
        for (String line : Files.readAllLines(manifest)) {
            if (line.isBlank()) continue;
            String[] p = line.split("\t");
            String key = p[2];
            ClassBundle b = bundles.computeIfAbsent(key, k -> {
                ClassBundle nb = new ClassBundle();
                nb.label = p[1];
                nb.inPath = Paths.get(p[2]);
                nb.outPath = Paths.get(p[3]);
                return nb;
            });
            b.ops.add(p);
        }

        int totalPending = 0;
        int totalAlready = 0;
        int classesChanged = 0;
        for (ClassBundle b : bundles.values()) {
            byte[] raw = Files.readAllBytes(b.inPath);
            ClassNode cn = new ClassNode();
            new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
            int classPending = 0;
            int classAlready = 0;
            for (String[] p : b.ops) {
                String kind = p[0];
                Set<String> methods = p[4].equals("-") ? Set.of() : new LinkedHashSet<>(Arrays.asList(p[4].split(",")));
                int expected = Integer.parseInt(p[5]);
                int[] res;
                switch (kind) {
                    case "GRAVE_PREREMOVE" -> res = opGravePreRemove(cn, b.label, checkOnly);
                    case "HOLDER_CMP" -> res = opHolderCmp(cn, b.label, methods, expected, false, checkOnly);
                    case "HOLDER_CMP_MIXIN" -> res = opHolderCmp(cn, b.label, methods, expected, true, checkOnly);
                    case "HOLOGRAM_SETREMOVED" -> res = opHologramSetRemoved(cn, b.label, checkOnly);
                    case "FERRO_REMOVE" -> res = opFerroRemove(cn, b.label, checkOnly);
                    case "GET_ARCING_SL" -> res = opGetArcingSl(cn, b.label, checkOnly);
                    case "ENDER_BULLET_HIT" -> res = opEnderBulletHit(cn, b.label, checkOnly);
                    case "ENDERLING_SL" -> res = opEnderlingSl(cn, b.label, checkOnly);
                    case "GHOST_SUNBURN" -> res = opGhostSunburn(cn, b.label, checkOnly);
                    case "BC_SWAP_FINALLY" -> res = opBcSwapFinally(cn, b.label, checkOnly);
                    case "BC_ATTACK_CLEANUP" -> res = opBcAttackCleanup(cn, b.label, checkOnly);
                    case "AWARD_KILL_BRIDGE" -> res = opAwardKillBridge(cn, b.label, checkOnly);
                    case "TENDON_ACTION_BRIDGE" -> res = opTendonActionBridge(cn, b.label, checkOnly);
                    case "FLY_LIQUID_BRIDGE" -> res = opFlyLiquidBridge(cn, b.label, checkOnly);
                    case "CALC_ANIM_BRIDGE" -> res = opCalcAnimBridge(cn, b.label, checkOnly);
                    case "CHOP_LIQUID_BRIDGE" -> res = opChopLiquidBridge(cn, b.label, checkOnly);
                    case "INCINERATOR_TOOL_BRIDGE" -> res = opIncineratorToolBridge(cn, b.label, checkOnly);
                    case "INVULN_BRIDGE" -> res = opInvulnBridge(cn, b.label, checkOnly);
                    case "WITHER_ENCH_BRIDGE" -> res = opWitherEnchBridge(cn, b.label, checkOnly);
                    case "PITHOS_OPEN_BRIDGE" -> res = opPithosOpenBridge(cn, b.label, checkOnly);
                    case "CROWN_ENDER_BRIDGE" -> res = opCrownEnderBridge(cn, b.label, checkOnly);
                    case "SLOW_PROJ_LOAD_BRIDGE" -> res = opSlowProjLoadBridge(cn, b.label, checkOnly);
                    default -> throw new IllegalArgumentException("Unknown kind: " + kind);
                }
                if (res[0] + res[1] != expected) {
                    throw new IllegalStateException(
                        kind + " count mismatch in " + b.label + ": pending=" + res[0] + " already=" + res[1] + " expected=" + expected
                    );
                }
                classPending += res[0];
                classAlready += res[1];
                System.out.println((res[0] > 0 ? "PENDING " : "PATCHED ") + kind + " " + b.label + " pending=" + res[0] + " already=" + res[1]);
            }
            if (!checkOnly && classPending > 0) {
                Files.write(b.outPath, writeClass(cn, b.label));
                classesChanged++;
            }
            totalPending += classPending;
            totalAlready += classAlready;
        }
        System.out.println(
            "SUMMARY mode=" + (checkOnly ? "check" : "apply")
            + " classes=" + bundles.size()
            + " classes_changed=" + classesChanged
            + " pending=" + totalPending
            + " already=" + totalAlready
        );
        if (checkOnly && totalPending > 0) {
            System.exit(1);
        }
    }
}
"""


def build_jobs() -> dict[str, list[dict]]:
    jobs: dict[str, list[dict]] = {
        QOL_JAR: [
            {
                "kind": "GRAVE_PREREMOVE",
                "cls": "de/maxhenkel/gravestone/tileentity/GraveStoneTileEntity.class",
                "methods": ["-"],
                "expected": 1,
            },
            {
                "kind": "INVULN_BRIDGE",
                "cls": "com/serilum/collective_common_neoforge/fakeplayer/FakePlayer.class",
                "methods": ["-"],
                "expected": 1,
            },
            {
                "kind": "HOLDER_CMP",
                "cls": "com/direwolf20/buildinggadgets2/util/ItemStackKey.class",
                "methods": ["equals(Ljava/lang/Object;)Z"],
                "expected": 1,
            },
        ],
        CURIOS_JAR: [
            {
                "kind": "HOLDER_CMP",
                "cls": "artifacts/component/ability/EquipmentAttributeModifier.class",
                "methods": ["onAttributeUpdated(Lnet/minecraft/world/entity/LivingEntity;)V"],
                "expected": 1,
            },
        ],
        BC_JAR: [
            {
                "kind": "BC_SWAP_FINALLY",
                "cls": "net/bettercombat/logic/PlayerAttackHelper.class",
                "methods": ["-"],
                "expected": 1,
            },
            {
                "kind": "BC_ATTACK_CLEANUP",
                "cls": "net/bettercombat/network/ServerNetwork.class",
                "methods": ["-"],
                "expected": 1,
            },
        ],
        AC_JAR: [
            {
                "kind": "HOLOGRAM_SETREMOVED",
                "cls": "com/github/alexmodguy/alexscaves/server/block/blockentity/HologramProjectorBlockEntity.class",
                "methods": ["-"],
                "expected": 1,
            },
            {
                "kind": "FERRO_REMOVE",
                "cls": "com/github/alexmodguy/alexscaves/server/entity/living/FerrouslimeEntity.class",
                "methods": ["-"],
                "expected": 1,
            },
            {
                "kind": "GET_ARCING_SL",
                "cls": "com/github/alexmodguy/alexscaves/server/entity/item/TephraEntity.class",
                "methods": ["-"],
                "expected": 1,
            },
            {
                "kind": "GET_ARCING_SL",
                "cls": "com/github/alexmodguy/alexscaves/server/entity/item/WaterBoltEntity.class",
                "methods": ["-"],
                "expected": 1,
            },
            {
                "kind": "CHOP_LIQUID_BRIDGE",
                "cls": "com/github/alexmodguy/alexscaves/server/block/DinosaurChopBlock.class",
                "methods": ["-"],
                "expected": 1,
            },
            {
                "kind": "HOLDER_CMP_MIXIN",
                "cls": "com/github/alexmodguy/alexscaves/mixin/NaturalSpawnerMixin.class",
                "methods": [
                    "getCaveCreatureSpawnPos(Lnet/minecraft/world/level/ServerLevelAccessor;Lnet/minecraft/util/RandomSource;Lnet/minecraft/core/Holder;Lnet/minecraft/world/entity/EntityType;II)Lnet/minecraft/core/BlockPos;"
                ],
                "expected": 1,
            },
            {
                "kind": "HOLDER_CMP",
                "cls": "com/github/alexmodguy/alexscaves/client/render/misc/CaveMapRenderer.class",
                "methods": ["isBorderBiome(Lnet/minecraft/core/Registry;Lnet/minecraft/core/Holder;II)Z"],
                "expected": 4,
            },
        ],
        AM_JAR: [
            {
                "kind": "AWARD_KILL_BRIDGE",
                "cls": "com/github/alexthe666/alexsmobs/entity/EntityBaldEagle.class",
                "methods": ["-"],
                "expected": 1,
            },
            {
                "kind": "AWARD_KILL_BRIDGE",
                "cls": "com/github/alexthe666/alexsmobs/entity/EntityTiger.class",
                "methods": ["-"],
                "expected": 1,
            },
            {
                "kind": "TENDON_ACTION_BRIDGE",
                "cls": "com/github/alexthe666/alexsmobs/item/ItemTendonWhip.class",
                "methods": ["-"],
                "expected": 1,
            },
            {
                "kind": "FLY_LIQUID_BRIDGE",
                "cls": "com/github/alexthe666/alexsmobs/entity/EntityFly.class",
                "methods": ["-"],
                "expected": 1,
            },
            {
                "kind": "CALC_ANIM_BRIDGE",
                "cls": "com/github/alexthe666/alexsmobs/entity/EntityCaiman.class",
                "methods": ["-"],
                "expected": 1,
            },
            {
                "kind": "CALC_ANIM_BRIDGE",
                "cls": "com/github/alexthe666/alexsmobs/entity/EntityRainFrog.class",
                "methods": ["-"],
                "expected": 1,
            },
            {
                "kind": "HOLDER_CMP",
                "cls": "com/github/alexthe666/alexsmobs/misc/AMCompat.class",
                "methods": [
                    "lambda$armorOf$0([DLnet/minecraft/core/Holder;Lnet/minecraft/world/entity/ai/attributes/AttributeModifier;)V",
                    "lambda$attackDamageOf$0([DLnet/minecraft/core/Holder;Lnet/minecraft/world/entity/ai/attributes/AttributeModifier;)V",
                ],
                "expected": 2,
            },
        ],
        CAT_JAR: [
            {
                "kind": "ENDER_BULLET_HIT",
                "cls": "com/github/L_Ender/cataclysm/entity/projectile/Ender_Guardian_Bullet_Entity.class",
                "methods": ["-"],
                "expected": 1,
            },
            {
                "kind": "INCINERATOR_TOOL_BRIDGE",
                "cls": "com/github/L_Ender/cataclysm/items/The_Incinerator.class",
                "methods": ["-"],
                "expected": 1,
            },
        ],
        IAF_JAR: [
            {
                "kind": "GHOST_SUNBURN",
                "cls": "com/github/alexthe666/iceandfire/entity/EntityGhost.class",
                "methods": ["-"],
                "expected": 1,
            },
            {
                "kind": "HOLDER_CMP",
                "cls": "com/github/alexthe666/iceandfire/entity/EntityGhost.class",
                "methods": ["canBeAffected(Lnet/minecraft/world/effect/MobEffectInstance;)Z"],
                "expected": 2,
            },
            {
                "kind": "HOLDER_CMP",
                "cls": "com/github/alexthe666/iceandfire/entity/EntityDreadScuttler.class",
                "methods": ["canBeAffected(Lnet/minecraft/world/effect/MobEffectInstance;)Z"],
                "expected": 1,
            },
            {
                "kind": "HOLDER_CMP",
                "cls": "com/github/alexthe666/iceandfire/entity/EntityHydra.class",
                "methods": ["canBeAffected(Lnet/minecraft/world/effect/MobEffectInstance;)Z"],
                "expected": 1,
            },
        ],
        GOETY_JAR: [
            {
                "kind": "HOLDER_CMP",
                "cls": "com/Polarice3/Goety/common/entities/boss/Apostle.class",
                "methods": ["getArrow(Lnet/minecraft/world/item/ItemStack;F)Lnet/minecraft/world/entity/projectile/arrow/AbstractArrow;"],
                "expected": 4,
            },
            {
                "kind": "WITHER_ENCH_BRIDGE",
                "cls": "com/Polarice3/Goety/common/entities/ally/undead/skeleton/WitherSkeletonServant.class",
                "methods": ["-"],
                "expected": 1,
            },
            {
                "kind": "PITHOS_OPEN_BRIDGE",
                "cls": "com/Polarice3/Goety/common/blocks/entities/PithosBlockEntity.class",
                "methods": ["-"],
                "expected": 2,
            },
            {
                "kind": "CROWN_ENDER_BRIDGE",
                "cls": "com/Polarice3/Goety/common/items/curios/MagicCrownItem.class",
                "methods": ["-"],
                "expected": 1,
            },
            {
                "kind": "HOLDER_CMP",
                "cls": "com/Polarice3/Goety/common/entities/neutral/ender/AbstractEnderling.class",
                "methods": [
                    "hurtWithCleanWater(Lnet/minecraft/world/damagesource/DamageSource;Lnet/minecraft/world/entity/projectile/throwableitemprojectile/ThrownSplashPotion;F)Z"
                ],
                "expected": 1,
            },
            {
                "kind": "ENDERLING_SL",
                "cls": "com/Polarice3/Goety/common/entities/neutral/ender/AbstractEnderling.class",
                "methods": ["-"],
                "expected": 1,
            },
            {
                "kind": "HOLDER_CMP",
                "cls": "com/Polarice3/Goety/common/entities/neutral/Wartling.class",
                "methods": ["canBeAffected(Lnet/minecraft/world/effect/MobEffectInstance;)Z"],
                "expected": 1,
            },
            {
                "kind": "HOLDER_CMP",
                "cls": "com/Polarice3/Goety/common/entities/ally/illager/SignalerServant.class",
                "methods": ["getAttributeValue(Lnet/minecraft/core/Holder;)D"],
                "expected": 1,
            },
            {
                "kind": "HOLDER_CMP",
                "cls": "com/Polarice3/Goety/common/entities/projectiles/ThrownBrew.class",
                "methods": [
                    "onHit(Lnet/minecraft/world/phys/HitResult;)V",
                    "onHitBlock(Lnet/minecraft/world/phys/BlockHitResult;)V",
                ],
                "expected": 2,
            },
            {
                "kind": "HOLDER_CMP",
                "cls": "com/Polarice3/Goety/common/entities/projectiles/AcidPool.class",
                "methods": [
                    "addAdditionalSaveData(Lnet/minecraft/world/level/storage/ValueOutput;)V",
                    "updateColor()V",
                ],
                "expected": 2,
            },
            {
                "kind": "HOLDER_CMP",
                "cls": "com/Polarice3/Goety/common/entities/util/AlliedEffectCloud.class",
                "methods": [
                    "addAdditionalSaveData(Lnet/minecraft/world/level/storage/ValueOutput;)V",
                    "updateColor()V",
                ],
                "expected": 2,
            },
            {
                "kind": "HOLDER_CMP",
                "cls": "com/Polarice3/Goety/common/entities/util/EffectBlastTrap.class",
                "methods": [
                    "addAdditionalSaveData(Lnet/minecraft/world/level/storage/ValueOutput;)V",
                    "updateColor()V",
                ],
                "expected": 2,
            },
            {
                "kind": "HOLDER_CMP",
                "cls": "com/Polarice3/Goety/common/blocks/BrewCauldronBlock.class",
                "methods": [
                    "useItemOn(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;Lnet/minecraft/world/phys/BlockHitResult;)Lnet/minecraft/world/InteractionResult;"
                ],
                "expected": 1,
            },
            {
                "kind": "HOLDER_CMP",
                "cls": "com/Polarice3/Goety/common/blocks/entities/BrewCauldronBlockEntity.class",
                "methods": ["getTargetLevel(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/entity/player/Player;)I"],
                "expected": 1,
            },
            {
                "kind": "HOLDER_CMP",
                "cls": "com/Polarice3/Goety/common/inventory/WitchRobeInventory.class",
                "methods": ["isWaterOrEmpty()Z"],
                "expected": 3,
            },
            {
                "kind": "HOLDER_CMP",
                "cls": "com/Polarice3/Goety/common/events/ItemEvents.class",
                "methods": ["PlayerInteractBlockEvents(Lnet/neoforged/neoforge/event/entity/player/PlayerInteractEvent$RightClickBlock;)V"],
                "expected": 1,
            },
            {
                "kind": "HOLDER_CMP",
                "cls": "com/Polarice3/Goety/common/entities/hostile/cultists/Heretic$1.class",
                "methods": [
                    "handleGameEvent(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/Holder;Lnet/minecraft/world/level/gameevent/GameEvent$Context;Lnet/minecraft/world/phys/Vec3;)Z"
                ],
                "expected": 1,
            },
            {
                "kind": "HOLDER_CMP",
                "cls": "com/Polarice3/Goety/common/entities/ally/illager/cultist/HereticServant$1.class",
                "methods": [
                    "handleGameEvent(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/Holder;Lnet/minecraft/world/level/gameevent/GameEvent$Context;Lnet/minecraft/world/phys/Vec3;)Z"
                ],
                "expected": 1,
            },
            {
                "kind": "HOLDER_CMP",
                "cls": "com/Polarice3/Goety/common/entities/ally/illager/raider/Prisoner.class",
                "methods": ["setVillagerData(Lnet/minecraft/world/entity/npc/villager/VillagerData;)V"],
                "expected": 1,
            },
            {
                "kind": "HOLDER_CMP",
                "cls": "com/Polarice3/Goety/common/entities/ally/undead/zombie/ZombieVillagerServant.class",
                "methods": ["setVillagerData(Lnet/minecraft/world/entity/npc/villager/VillagerData;)V"],
                "expected": 1,
            },
        ],
        PB_JAR: [
            {
                "kind": "SLOW_PROJ_LOAD_BRIDGE",
                "cls": "com/vicmatskiv/pointblank/entity/SlowProjectile.class",
                "methods": ["-"],
                "expected": 1,
            },
        ],
    }
    return jobs


def apply_jar_updates(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_name(jar_path.name + ".xhbh_tmp")
    if tmp_jar.exists():
        tmp_jar.unlink()
    try:
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            for zi in zin.infolist():
                if is_signature_entry(zi.filename):
                    continue
                seen.add(zi.filename)
                data = updates.get(zi.filename)
                if data is None:
                    data = zin.read(zi.filename)
                write_zip_entry(zout, zi, data)
            for name in sorted(updates):
                if name not in seen:
                    new_zi = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
                    new_zi.compress_type = zipfile.ZIP_DEFLATED
                    write_zip_entry(zout, new_zi, updates[name])
        verify_zip_integrity(tmp_jar)
        atomic_replace(tmp_jar, jar_path)
    finally:
        if tmp_jar.exists():
            tmp_jar.unlink()


def run_patcher(mods_dir: Path, check_only: bool) -> int:
    jobs = build_jobs()
    sep = ";" if sys.platform == "win32" else ":"
    asm_cp = sep.join(find_asm_paths())
    javac = find_java_tool("javac")
    java = find_java_tool("java")

    missing = [j for j in jobs if not (mods_dir / j).is_file()]
    if missing:
        print(f"Missing target jar(s) in {mods_dir}: {missing}", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="xhbh_combat_") as td:
        tmp = Path(td)
        src = tmp / "PatchXhbhCombatMobs.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        comp = subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
        if comp.returncode != 0:
            print(f"javac failed:\n{comp.stdout}\n{comp.stderr}", file=sys.stderr)
            return 2

        manifest_lines: list[str] = []
        outputs: list[tuple[str, str, Path]] = []
        file_map: dict[tuple[str, str], tuple[Path, Path]] = {}
        idx = 0
        for jar_name, jar_jobs in jobs.items():
            jar_path = mods_dir / jar_name
            with zipfile.ZipFile(jar_path, "r") as z:
                for job in jar_jobs:
                    cls = job["cls"]
                    key = (jar_name, cls)
                    if key not in file_map:
                        in_file = tmp / f"in_{idx}.class"
                        out_file = tmp / f"out_{idx}.class"
                        in_file.write_bytes(z.read(cls))
                        file_map[key] = (in_file, out_file)
                        outputs.append((jar_name, cls, out_file))
                        idx += 1
                    else:
                        in_file, out_file = file_map[key]
                    label = f"{jar_name}!{cls.removesuffix('.class')}"
                    fields = [
                        job["kind"],
                        label,
                        str(in_file),
                        str(out_file),
                        ",".join(job["methods"]),
                        str(job["expected"]),
                    ]
                    manifest_lines.append("\t".join(fields))

        manifest = tmp / "manifest.tsv"
        manifest.write_text("\n".join(manifest_lines) + "\n", encoding="utf-8")
        mode = "--check" if check_only else "--apply"
        run = subprocess.run(
            [java, "-cp", f"{tmp}{sep}{asm_cp}", "PatchXhbhCombatMobs", str(manifest), mode],
            capture_output=True,
            text=True,
        )
        if run.stdout:
            print(run.stdout, end="")
        if run.stderr:
            print(run.stderr, end="", file=sys.stderr)
        if check_only:
            return run.returncode
        if run.returncode != 0:
            return run.returncode

        by_jar: dict[str, dict[str, bytes]] = {}
        for jar_name, cls, out_file in outputs:
            if out_file.exists():
                by_jar.setdefault(jar_name, {})[cls] = out_file.read_bytes()
        for jar_name, updates in by_jar.items():
            jar_path = mods_dir / jar_name
            apply_jar_updates(jar_path, updates)
            verify_zip_integrity(jar_path)
            print(f"WROTE {jar_name}: {len(updates)} class(es), sha256={sha256_file(jar_path)}")
        return 0


def self_test(mods_dir: Path) -> int:
    jobs = build_jobs()
    with tempfile.TemporaryDirectory(prefix="xhbh_combat_st_") as td:
        d1 = Path(td) / "run1"
        d2 = Path(td) / "run2"
        d1.mkdir()
        d2.mkdir()
        orig_stored: dict[str, dict[str, tuple[int, int]]] = {}
        for jar_name in jobs:
            src_jar = mods_dir / jar_name
            shutil.copy2(src_jar, d1 / jar_name)
            shutil.copy2(src_jar, d2 / jar_name)
            with zipfile.ZipFile(src_jar, "r") as zf:
                orig_stored[jar_name] = {
                    zi.filename: (zi.CRC, zi.file_size)
                    for zi in zf.infolist()
                    if zi.compress_type == zipfile.ZIP_STORED and not is_signature_entry(zi.filename)
                }

        rc_pre = run_patcher(d1, check_only=True)
        rc1 = run_patcher(d1, check_only=False)
        if rc1 != 0:
            return rc1
        hashes1 = {j: sha256_file(d1 / j) for j in jobs}
        rc_post = run_patcher(d1, check_only=True)
        rc2 = run_patcher(d1, check_only=False)
        hashes1_idem = {j: sha256_file(d1 / j) for j in jobs}
        rc3 = run_patcher(d2, check_only=False)
        hashes2 = {j: sha256_file(d2 / j) for j in jobs}

        zip_ok = True
        stored_total = 0
        for jar_name in jobs:
            p = d1 / jar_name
            with zipfile.ZipFile(p, "r") as zf:
                if zf.testzip() is not None:
                    print(f"FAIL testzip() on {jar_name}", file=sys.stderr)
                    zip_ok = False
                names = zf.namelist()
                if len(names) != len(set(names)):
                    print(f"FAIL duplicate ZIP entries in {jar_name}", file=sys.stderr)
                    zip_ok = False
                info_map = {zi.filename: zi for zi in zf.infolist()}
                for fname, (crc, sz) in orig_stored[jar_name].items():
                    zi = info_map.get(fname)
                    if zi is None or zi.compress_type != zipfile.ZIP_STORED or zi.CRC != crc or zi.file_size != sz:
                        print(f"FAIL ZIP_STORED mismatch in {jar_name}!{fname}", file=sys.stderr)
                        zip_ok = False
                    stored_total += 1

        ok = (
            rc_pre == 1
            and rc_post == 0
            and rc2 == 0
            and rc3 == 0
            and hashes1 == hashes1_idem
            and hashes1 == hashes2
            and zip_ok
        )
        print(
            f"SELF_TEST pre_rc={rc_pre} post_rc={rc_post} IDEM={hashes1 == hashes1_idem} "
            f"DET={hashes1 == hashes2} ZIP_OK={zip_ok} STORED_CHECKED={stored_total} OK={ok}"
        )
        for j in jobs:
            print(f"  {j}: {hashes1[j]}")
        return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("mods_dir", type=Path, help="Directory containing the target mod JARs")
    args = ap.parse_args()
    if args.check:
        return run_patcher(args.mods_dir, check_only=True)
    if args.apply:
        return run_patcher(args.mods_dir, check_only=False)
    return self_test(args.mods_dir)


if __name__ == "__main__":
    raise SystemExit(main())
