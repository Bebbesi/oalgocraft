#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for The_Undergarden-26.4-0.9.9.jar (Wave 3 Slice 12).

Fixes 28 proven bugs in The Undergarden (MC 26.4 / NeoForge 26.4):
1. CarvedGloomgourdBlock.trySpawnMinion: read row 1 (not AIOOBE row 2) of 2-row pattern and
   null-check created Minion entity.
2. DepthrockPotBlockEntity.clearContent: use Collections.fill(items, EMPTY) + setChanged()
   instead of NonNullList.clear() (UnsupportedOperationException on fixed-size list).
3. UndergardenData.write (network): writeInt(uthericHits) to match readInt() (was writeFloat).
4. UGBucketItem.getCraftingRemainder: preserve actual ItemInstance components (ItemStack copy or
   STORED_FLUID + CONSUMABLE) instead of copying empty default typeHolder components.
5. UGBucketItem.use: strip STORED_FLUID & CONSUMABLE from returned bucket in survival after
   placing a fluid+entity bucket (prevents fluid duplication).
6. UGBucketItem.finishUsingItem: return player.getItemInHand(usedHand) after tx.commit() instead
   of stale stack still holding 1000 mB MILK.
7. UGBucketItem.tryPickupFluid: pass filled-fluid copy to CriteriaTriggers.FILLED_BUCKET.
8. AddMobEffectHitEffect.apply: copy MobEffectInstance so static GOO_BALL instance is not
   permanently depleted to duration 0.
9. InfuserBlockEntity.serverTick: ensure infusingTotalTime is initialized from recipe when
   progress==0 or totalTime<=0, and check progress >= totalTime (was ==).
10. InfuserBlockEntity.setChanged: only call level.setBlock when !isClientSide() and state differs.
11. InfuserBlockEntity.infuse: preserve custom infusionMax, clamp fuel consumed to ceil(missing/600)
    without Math.clamp(fuel, 1, 0) IAE when infusionMax < 600.
12. InfuserBlockEntity.setItem: recompute infusingTotalTime/reset progress for fuel slots 1 & 2
    as well as input slot 0.
13. UthericInfectionEvents.{tickUthericInfection,onEntityHit}: preserve custom infusionMax when
    draining armor infusion; reset uthericHits to 0 when infection drops below 20.0F and clamp >= 0.
14. PurityEffect.applyEffectTick: clamp uthericInfection >= 0.0F.
15. UndergardenCommonEvents.angerDenizensWhenCampfireIsBroken: instanceof ServerPlayer guard.
16. CloggrumShieldSpecialRenderer.submit: use entitySolidGlint(sprite.atlasLocation()) with
    this.sprites.get(sprite) instead of entitySolid(sprite.texture()) with null sprite.
17. SmogstemTrunkPlacer.placeTrunk: use ceil(thiccness) (not ceil(treeBaseHeight)) and place
    downward logs at -y (not +y).
18. AncientRootFeature.{place,rootState}: clamp horizontal walk <= 10 (max write offset 11), only
    replace empty blocks, and guard rogdoricProbability <= 0 against RandomSource.nextInt IAE.
19. SmogVentFeature.place: use level.getMinY()+2 (not hardcoded 2), shift pos before checking
    pos.above(7), and place SMOG_VENT once after the cone loop.
20. SmogVentBlock.updateShape: check neighborState.is(Blocks.WATER) (not state).
21. ThornreedBlock.randomTick: stop overwriting pos's WATERLOGGED with pos.above()'s water state.
22. SpreadingDeepturfBlock.performBonemeal: roll deepturfOrShimmerweed(random) once per iteration.
23. UtheriumCrystalFeature$LargeCrystal.placeBlocks: break if level.isOutsideBuildHeight(pos).
24. Muncher.aiStep: parenthesize (horizontalCollision || verticalCollision) && canEntityGrief.
25. ForgottenGuardian.isImmobile: fix inverted Peaceful check (== PEACEFUL || super).
26. Dweller.mobInteract: guard convertTo with !isClientSide() and consume stack respecting creative.
27. Boomgourd.explode + BoomgourdBlock.{onCaughtFire,useItemOn}: respect GameRules.TNT_EXPLODES
    and return InteractionResult.SUCCESS when lit.
28. Stoneborn.{addOffersFromItemListings,addAdditionalSaveData,readAdditionalSaveData}: cap
    offer-generation attempts and persist/restore MerchantOffers via MerchantOffers.CODEC.
29. Rotbelcher.handleEntityEvent: call super.handleEntityEvent(id) for other event IDs.
30. Rotbelcher$RotbelcherShootGoal.tick: spawn projectile at rotbelcher.getZ() + vec3.z
    (was projectile.getZ() + vec3.z).
31. Forgotten.populateDefaultEquipmentSlots: use optional structure lookup and check
    getStructureWithPieceAt(...).isValid() instead of holderOrThrow + getY() <= 0.
32. UndergardenSpawnEvents.fixupSpawnHeight: use level.getMinY() instead of hardcoded 0.
33. CreateCritParticlePacket.lambda$handle$0: null-check Minecraft.getInstance().level.
34. CloggrumBucketModel.TEXTURE_MAP & GrongletRender.TEXTURE_CACHE: use ConcurrentHashMap.
35. SlingshotProjectile.{onHitBlock,handleEntityEvent}: guard ricochetTimes <= 0 and null ammo.
36. SlingshotItem.getMaxDamage: cache registryAccessStatic() and use optional lookup.
37. ShardTorchBlock.drawParticlesTo: avoid 0/0.0 NaN when particles <= 1.
38. TotemBeamParticle.tick: avoid 1.0/0 Infinity on final tick.
39. UGClientRegistrationEvents.lambda$registerItemDecorations$1: guard infusionMax > 0.

Uses ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS (NO COMPUTE_FRAMES), explicit
F_NEW FrameNodes only when needed, CheckClassAdapter + BasicVerifier, and deterministic ZIP dates.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_ASM_DIR = Path(r"C:\oalgocraft\_tech_lab_server\libraries\org\ow2\asm")
DEFAULT_JDK_BIN = Path(r"C:\oalgocraft\_build\jdk25\bin")
DEFAULT_TARGET_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\The_Undergarden-26.4-0.9.9.jar")
DETERMINISTIC_ZIP_DATE = (2026, 1, 1, 0, 0, 0)

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchUndergardenV25 {
    static final String V25_MARKER_TAG = "oalgo$v25_";

    static void require(boolean cond, String msg) {
        if (!cond) throw new IllegalStateException("Anchor failed: " + msg);
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return true;
        }
        return false;
    }

    static MethodNode getMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n;
        while (cur != null && (cur.getOpcode() < 0)) cur = cur.getNext();
        return cur;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n;
        while (cur != null && (cur.getOpcode() < 0)) cur = cur.getPrevious();
        return cur;
    }

    static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        ClassReader cr = new ClassReader(out);
        ClassNode verifyNode = new ClassNode();
        cr.accept(new CheckClassAdapter(verifyNode, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : verifyNode.methods) {
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(verifyNode.name, mn);
            } catch (Exception e) {
                throw new IllegalStateException(
                    "BasicVerifier failed for " + verifyNode.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    // 1. CarvedGloomgourdBlock.trySpawnMinion
    static boolean patchCarvedGloomgourd(ClassNode cn) {
        MethodNode mn = getMethod(cn, "trySpawnMinion",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)V");
        if (hasMethod(cn, "oalgo$v25_placeMinion",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/level/block/state/pattern/BlockPattern$BlockPatternMatch;Lquek/undergarden/entity/Minion;)V")) {
            return false;
        }
        // Change getBlock(0, 2, 0) -> getBlock(0, 1, 0) and null-check minionEntity
        // Find `checkcast Minion; astore 4`
        AbstractInsnNode storeMinion = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode tin && tin.getOpcode() == Opcodes.CHECKCAST
                    && tin.desc.equals("quek/undergarden/entity/Minion")) {
                AbstractInsnNode nx = nextReal(n.getNext());
                if (nx instanceof VarInsnNode vin && vin.getOpcode() == Opcodes.ASTORE && vin.var == 4) {
                    storeMinion = nx;
                    break;
                }
            }
        }
        require(storeMinion != null, "CarvedGloomgourdBlock minion astore 4");
        // Clear all instructions/frames between storeMinion.next and the label before final RETURN
        AbstractInsnNode end = mn.instructions.getLast();
        while (end != null && end.getOpcode() != Opcodes.RETURN) end = end.getPrevious();
        require(end != null, "CarvedGloomgourdBlock RETURN");
        AbstractInsnNode beforeEndLabel = end;
        while (beforeEndLabel.getPrevious() instanceof LabelNode || beforeEndLabel.getPrevious() instanceof FrameNode || beforeEndLabel.getPrevious() instanceof LineNumberNode) {
            if (beforeEndLabel.getPrevious() instanceof LabelNode) {
                beforeEndLabel = beforeEndLabel.getPrevious();
                break;
            }
            beforeEndLabel = beforeEndLabel.getPrevious();
        }
        AbstractInsnNode cur = storeMinion.getNext();
        while (cur != null && cur != beforeEndLabel && cur != end) {
            AbstractInsnNode nx = cur.getNext();
            if (cur.getOpcode() >= 0 || cur instanceof FrameNode) {
                mn.instructions.remove(cur);
            }
            cur = nx;
        }
        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 1));
        call.add(new VarInsnNode(Opcodes.ALOAD, 3));
        call.add(new VarInsnNode(Opcodes.ALOAD, 4));
        call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$v25_placeMinion",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/level/block/state/pattern/BlockPattern$BlockPatternMatch;Lquek/undergarden/entity/Minion;)V", false));
        mn.instructions.insertBefore(beforeEndLabel, call);

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$v25_placeMinion",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/level/block/state/pattern/BlockPattern$BlockPatternMatch;Lquek/undergarden/entity/Minion;)V",
            null, null);
        LabelNode lblDone = new LabelNode();
        LabelNode lblLoop = new LabelNode();
        LabelNode lblAfterLoop = new LabelNode();
        InsnList hi = helper.instructions;
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lblAfterLoop));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new InsnNode(Opcodes.ICONST_1));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/minecraft/world/level/block/state/pattern/BlockPattern$BlockPatternMatch",
            "getBlock", "(III)Lnet/minecraft/world/level/block/state/pattern/BlockInWorld;", false));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/minecraft/world/level/block/state/pattern/BlockInWorld",
            "getPos", "()Lnet/minecraft/core/BlockPos;", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        hi.add(new InsnNode(Opcodes.I2D));
        hi.add(new LdcInsnNode(0.5D));
        hi.add(new InsnNode(Opcodes.DADD));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        hi.add(new InsnNode(Opcodes.I2D));
        hi.add(new LdcInsnNode(1.0D));
        hi.add(new InsnNode(Opcodes.DADD));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        hi.add(new InsnNode(Opcodes.I2D));
        hi.add(new LdcInsnNode(0.5D));
        hi.add(new InsnNode(Opcodes.DADD));
        hi.add(new InsnNode(Opcodes.FCONST_0));
        hi.add(new InsnNode(Opcodes.FCONST_0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "quek/undergarden/entity/Minion", "snapTo", "(DDDFF)V", false));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level",
            "addFreshEntity", "(Lnet/minecraft/world/entity/Entity;)Z", false));
        hi.add(new InsnNode(Opcodes.POP));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new LdcInsnNode(Type.getObjectType("net/minecraft/server/level/ServerPlayer")));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "quek/undergarden/entity/Minion",
            "getBoundingBox", "()Lnet/minecraft/world/phys/AABB;", false));
        hi.add(new LdcInsnNode(5.0D));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/AABB",
            "inflate", "(D)Lnet/minecraft/world/phys/AABB;", false));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level",
            "getEntitiesOfClass", "(Ljava/lang/Class;Lnet/minecraft/world/phys/AABB;)Ljava/util/List;", false));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        hi.add(lblLoop);
        hi.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{
            "net/minecraft/world/level/Level",
            "net/minecraft/world/level/block/state/pattern/BlockPattern$BlockPatternMatch",
            "quek/undergarden/entity/Minion",
            "net/minecraft/core/BlockPos",
            "java/util/Iterator"
        }, 0, new Object[]{}));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lblAfterLoop));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerPlayer"));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 5));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/advancements/triggers/CriteriaTriggers",
            "SUMMONED_ENTITY", "Lnet/minecraft/advancements/triggers/SummonedEntityTrigger;"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/advancements/triggers/SummonedEntityTrigger",
            "trigger", "(Lnet/minecraft/server/level/ServerPlayer;Lnet/minecraft/world/entity/Entity;)V", false));
        hi.add(new JumpInsnNode(Opcodes.GOTO, lblLoop));
        hi.add(lblAfterLoop);
        hi.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{
            "net/minecraft/world/level/Level",
            "net/minecraft/world/level/block/state/pattern/BlockPattern$BlockPatternMatch",
            "quek/undergarden/entity/Minion"
        }, 0, new Object[]{}));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "updatePatternBlocks",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/level/block/state/pattern/BlockPattern$BlockPatternMatch;)V", false));
        hi.add(lblDone);
        hi.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(helper);
        return true;
    }

    // 2. DepthrockPotBlockEntity.clearContent
    static boolean patchDepthrockPotBE(ClassNode cn) {
        MethodNode mn = getMethod(cn, "clearContent", "()V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.owner.equals("java/util/Collections") && m.name.equals("fill")) {
                return false;
            }
        }
        MethodInsnNode clearCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.owner.equals("net/minecraft/core/NonNullList")
                    && m.name.equals("clear") && m.desc.equals("()V")) {
                clearCall = m;
                break;
            }
        }
        require(clearCall != null, "DepthrockPotBlockEntity NonNullList.clear()");
        InsnList repl = new InsnList();
        repl.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/ItemStack",
            "EMPTY", "Lnet/minecraft/world/item/ItemStack;"));
        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections",
            "fill", "(Ljava/util/List;Ljava/lang/Object;)V", false));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "setChanged", "()V", false));
        mn.instructions.insertBefore(clearCall, repl);
        mn.instructions.remove(clearCall);
        return true;
    }

    // 3. UndergardenData.write (RegistryFriendlyByteBuf)
    static boolean patchUndergardenData(ClassNode cn) {
        MethodNode mn = getMethod(cn, "write",
            "(Lnet/minecraft/network/RegistryFriendlyByteBuf;Lquek/undergarden/component/UndergardenData;Z)V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && f.name.equals("uthericHits") && f.desc.equals("I")) {
                AbstractInsnNode n1 = nextReal(n.getNext());
                if (n1 != null && n1.getOpcode() == Opcodes.I2F) {
                    AbstractInsnNode n2 = nextReal(n1.getNext());
                    require(n2 instanceof MethodInsnNode m && m.name.equals("writeFloat"),
                        "UndergardenData writeFloat after uthericHits i2f");
                    mn.instructions.remove(n1);
                    mn.instructions.set(n2, new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                        "net/minecraft/network/RegistryFriendlyByteBuf",
                        "writeInt", "(I)Lnet/minecraft/network/FriendlyByteBuf;", false));
                    return true;
                }
                if (n1 instanceof MethodInsnNode m && m.name.equals("writeInt")) {
                    return false;
                }
            }
        }
        throw new IllegalStateException("Anchor failed: UndergardenData.write uthericHits");
    }

    // 4-7. UGBucketItem
    static boolean patchUGBucketItem(ClassNode cn) {
        boolean changed = false;

        // 4. getCraftingRemainder
        if (!hasMethod(cn, "oalgo$v25_copyForRemainder",
                "(Lnet/minecraft/world/item/ItemInstance;)Lnet/minecraft/world/item/ItemStack;")) {
            MethodNode mn = getMethod(cn, "getCraftingRemainder",
                "(Lnet/minecraft/world/item/ItemInstance;)Lnet/minecraft/world/item/ItemStackTemplate;");
            AbstractInsnNode first = mn.instructions.getFirst();
            AbstractInsnNode storeCopy = null;
            for (AbstractInsnNode n = first; n != null; n = n.getNext()) {
                if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE && v.var == 2) {
                    storeCopy = n;
                    break;
                }
            }
            require(storeCopy != null, "UGBucketItem.getCraftingRemainder astore 2");
            AbstractInsnNode stopAt = null;
            for (AbstractInsnNode n = storeCopy.getNext(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m && m.owner.equals("net/minecraft/world/item/ItemStack")
                        && m.name.equals("applyComponents")) {
                    stopAt = n;
                    break;
                }
            }
            require(stopAt != null, "UGBucketItem.getCraftingRemainder applyComponents");
            AbstractInsnNode after = stopAt.getNext();
            AbstractInsnNode cur = first;
            while (cur != null && cur != after) {
                AbstractInsnNode nx = cur.getNext();
                if (cur.getOpcode() >= 0) mn.instructions.remove(cur);
                cur = nx;
            }
            InsnList rep = new InsnList();
            rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
            rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$v25_copyForRemainder",
                "(Lnet/minecraft/world/item/ItemInstance;)Lnet/minecraft/world/item/ItemStack;", false));
            rep.add(new VarInsnNode(Opcodes.ASTORE, 2));
            mn.instructions.insertBefore(after, rep);

            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$v25_copyForRemainder",
                "(Lnet/minecraft/world/item/ItemInstance;)Lnet/minecraft/world/item/ItemStack;",
                null, null);
            LabelNode lblNotStack = new LabelNode();
            LabelNode lblNoFluid = new LabelNode();
            LabelNode lblNoCons = new LabelNode();
            InsnList hi = h.instructions;
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/item/ItemStack"));
            hi.add(new JumpInsnNode(Opcodes.IFEQ, lblNotStack));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
            hi.add(new InsnNode(Opcodes.ICONST_1));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack",
                "copyWithCount", "(I)Lnet/minecraft/world/item/ItemStack;", false));
            hi.add(new InsnNode(Opcodes.ARETURN));
            hi.add(lblNotStack);
            hi.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/world/item/ItemInstance"}, 0, new Object[]{}));
            hi.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/item/ItemStack"));
            hi.add(new InsnNode(Opcodes.DUP));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/item/ItemInstance",
                "typeHolder", "()Lnet/minecraft/core/Holder;", true));
            hi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/item/ItemStack",
                "<init>", "(Lnet/minecraft/core/Holder;)V", false));
            hi.add(new VarInsnNode(Opcodes.ASTORE, 1));
            hi.add(new FieldInsnNode(Opcodes.GETSTATIC, "quek/undergarden/registry/UGDataComponents",
                "STORED_FLUID", "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/registries/DeferredHolder",
                "get", "()Ljava/lang/Object;", false));
            hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/component/DataComponentType"));
            hi.add(new VarInsnNode(Opcodes.ASTORE, 2));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/item/ItemInstance",
                "get", "(Lnet/minecraft/core/component/DataComponentType;)Ljava/lang/Object;", true));
            hi.add(new VarInsnNode(Opcodes.ASTORE, 3));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
            hi.add(new JumpInsnNode(Opcodes.IFNULL, lblNoFluid));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack",
                "set", "(Lnet/minecraft/core/component/DataComponentType;Ljava/lang/Object;)Ljava/lang/Object;", false));
            hi.add(new InsnNode(Opcodes.POP));
            hi.add(lblNoFluid);
            hi.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
                "net/minecraft/world/item/ItemInstance",
                "net/minecraft/world/item/ItemStack",
                "net/minecraft/core/component/DataComponentType",
                "java/lang/Object"
            }, 0, new Object[]{}));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/component/DataComponents",
                "CONSUMABLE", "Lnet/minecraft/core/component/DataComponentType;"));
            hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/item/ItemInstance",
                "get", "(Lnet/minecraft/core/component/DataComponentType;)Ljava/lang/Object;", true));
            hi.add(new VarInsnNode(Opcodes.ASTORE, 4));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
            hi.add(new JumpInsnNode(Opcodes.IFNULL, lblNoCons));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hi.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/component/DataComponents",
                "CONSUMABLE", "Lnet/minecraft/core/component/DataComponentType;"));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack",
                "set", "(Lnet/minecraft/core/component/DataComponentType;Ljava/lang/Object;)Ljava/lang/Object;", false));
            hi.add(new InsnNode(Opcodes.POP));
            hi.add(lblNoCons);
            hi.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{
                "net/minecraft/world/item/ItemInstance",
                "net/minecraft/world/item/ItemStack",
                "net/minecraft/core/component/DataComponentType",
                "java/lang/Object",
                "java/lang/Object"
            }, 0, new Object[]{}));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hi.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
            changed = true;
        }

        // 5. use(): strip STORED_FLUID + CONSUMABLE from emptyBucket in survival after tryPlaceFluid + spawnEntityFromBucket
        if (!hasMethod(cn, "oalgo$v25_stripFluidIfSurvival",
                "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/entity/player/Player;)Lnet/minecraft/world/item/ItemStack;")) {
            MethodNode mn = getMethod(cn, "use",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;)Lnet/minecraft/world/InteractionResult;");
            // First spawnEntityFromBucket call is inside hasFluid branch
            AbstractInsnNode call = null;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m && m.owner.equals(cn.name)
                        && m.name.equals("spawnEntityFromBucket")) {
                    call = n;
                    break;
                }
            }
            require(call != null, "UGBucketItem.use first spawnEntityFromBucket");
            InsnList add = new InsnList();
            add.add(new VarInsnNode(Opcodes.ALOAD, 2));
            add.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$v25_stripFluidIfSurvival",
                "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/entity/player/Player;)Lnet/minecraft/world/item/ItemStack;", false));
            mn.instructions.insert(call, add);

            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$v25_stripFluidIfSurvival",
                "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/entity/player/Player;)Lnet/minecraft/world/item/ItemStack;",
                null, null);
            LabelNode lblRet = new LabelNode();
            InsnList hi = h.instructions;
            hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player",
                "hasInfiniteMaterials", "()Z", false));
            hi.add(new JumpInsnNode(Opcodes.IFNE, lblRet));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new FieldInsnNode(Opcodes.GETSTATIC, "quek/undergarden/registry/UGDataComponents",
                "STORED_FLUID", "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack",
                "remove", "(Ljava/util/function/Supplier;)Ljava/lang/Object;", false));
            hi.add(new InsnNode(Opcodes.POP));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/component/DataComponents",
                "CONSUMABLE", "Lnet/minecraft/core/component/DataComponentType;"));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack",
                "remove", "(Lnet/minecraft/core/component/DataComponentType;)Ljava/lang/Object;", false));
            hi.add(new InsnNode(Opcodes.POP));
            hi.add(lblRet);
            hi.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{
                "net/minecraft/world/item/ItemStack",
                "net/minecraft/world/entity/player/Player"
            }, 0, new Object[]{}));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
            changed = true;
        }

        // 6. finishUsingItem: return player.getItemInHand(player.getUsedItemHand()) after tx.commit()
        {
            MethodNode mn = getMethod(cn, "finishUsingItem",
                "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/LivingEntity;)Lnet/minecraft/world/item/ItemStack;");
            boolean already = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m && m.name.equals("getItemInHand")) {
                    already = true;
                    break;
                }
            }
            if (!already) {
                AbstractInsnNode commit = null;
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode m && m.owner.equals("net/neoforged/neoforge/transfer/transaction/Transaction")
                            && m.name.equals("commit")) {
                        commit = n;
                        break;
                    }
                }
                require(commit != null, "UGBucketItem.finishUsingItem tx.commit()");
                AbstractInsnNode store8 = null;
                for (AbstractInsnNode n = commit.getNext(); n != null; n = n.getNext()) {
                    if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE && v.var == 8) {
                        store8 = n;
                        break;
                    }
                }
                require(store8 != null, "UGBucketItem.finishUsingItem astore 8");
                AbstractInsnNode cur = commit.getNext();
                while (cur != null && cur != store8) {
                    AbstractInsnNode nx = cur.getNext();
                    if (cur.getOpcode() >= 0) mn.instructions.remove(cur);
                    cur = nx;
                }
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, 5));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 5));
                rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player",
                    "getUsedItemHand", "()Lnet/minecraft/world/InteractionHand;", false));
                rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player",
                    "getItemInHand", "(Lnet/minecraft/world/InteractionHand;)Lnet/minecraft/world/item/ItemStack;", false));
                mn.instructions.insertBefore(store8, rep);
                changed = true;
            }
        }

        // 7. tryPickupFluid: pass filled copy to CriteriaTriggers.FILLED_BUCKET
        if (!hasMethod(cn, "oalgo$v25_filledStackForTrigger",
                "(Lnet/minecraft/world/item/ItemStack;Lnet/neoforged/neoforge/fluids/FluidStack;)Lnet/minecraft/world/item/ItemStack;")) {
            MethodNode mn = getMethod(cn, "tryPickupFluid",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;Lnet/neoforged/neoforge/transfer/transaction/TransactionContext;)Lnet/minecraft/world/InteractionResult;");
            AbstractInsnNode trig = null;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m && m.owner.equals("net/minecraft/advancements/triggers/FilledBucketTrigger")
                        && m.name.equals("trigger")) {
                    trig = n;
                    break;
                }
            }
            require(trig != null, "UGBucketItem.tryPickupFluid FILLED_BUCKET.trigger");
            AbstractInsnNode arg = prevReal(trig.getPrevious());
            require(arg instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 5,
                "UGBucketItem.tryPickupFluid aload 5 before trigger");
            InsnList rep = new InsnList();
            rep.add(new VarInsnNode(Opcodes.ALOAD, 9));
            rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$v25_filledStackForTrigger",
                "(Lnet/minecraft/world/item/ItemStack;Lnet/neoforged/neoforge/fluids/FluidStack;)Lnet/minecraft/world/item/ItemStack;", false));
            mn.instructions.insert(arg, rep);

            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$v25_filledStackForTrigger",
                "(Lnet/minecraft/world/item/ItemStack;Lnet/neoforged/neoforge/fluids/FluidStack;)Lnet/minecraft/world/item/ItemStack;",
                null, null);
            InsnList hi = h.instructions;
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new InsnNode(Opcodes.ICONST_1));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack",
                "copyWithCount", "(I)Lnet/minecraft/world/item/ItemStack;", false));
            hi.add(new VarInsnNode(Opcodes.ASTORE, 2));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hi.add(new FieldInsnNode(Opcodes.GETSTATIC, "quek/undergarden/registry/UGDataComponents",
                "STORED_FLUID", "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/fluids/SimpleFluidContent",
                "copyOf", "(Lnet/neoforged/neoforge/fluids/FluidStack;)Lnet/neoforged/neoforge/fluids/SimpleFluidContent;", false));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack",
                "set", "(Ljava/util/function/Supplier;Ljava/lang/Object;)Ljava/lang/Object;", false));
            hi.add(new InsnNode(Opcodes.POP));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hi.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
            changed = true;
        }
        return changed;
    }

    // 8. AddMobEffectHitEffect.apply
    static boolean patchAddMobEffectHitEffect(ClassNode cn) {
        MethodNode mn = getMethod(cn, "apply",
            "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/item/ItemStack;Lquek/undergarden/entity/projectile/slingshot/SlingshotProjectile;Lnet/minecraft/world/phys/HitResult;)Z");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode t && t.getOpcode() == Opcodes.NEW
                    && t.desc.equals("net/minecraft/world/effect/MobEffectInstance")) {
                return false;
            }
        }
        AbstractInsnNode instCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.owner.equals(cn.name) && m.name.equals("instance")
                    && m.desc.equals("()Lnet/minecraft/world/effect/MobEffectInstance;")) {
                instCall = n;
                break;
            }
        }
        require(instCall != null, "AddMobEffectHitEffect.apply instance()");
        AbstractInsnNode aload0 = prevReal(instCall.getPrevious());
        require(aload0 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0,
            "AddMobEffectHitEffect.apply aload 0");
        InsnList pre = new InsnList();
        pre.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/effect/MobEffectInstance"));
        pre.add(new InsnNode(Opcodes.DUP));
        mn.instructions.insertBefore(aload0, pre);
        mn.instructions.insert(instCall, new MethodInsnNode(Opcodes.INVOKESPECIAL,
            "net/minecraft/world/effect/MobEffectInstance", "<init>",
            "(Lnet/minecraft/world/effect/MobEffectInstance;)V", false));
        return true;
    }

    // 9-12. InfuserBlockEntity
    static boolean patchInfuserBE(ClassNode cn) {
        boolean changed = false;

        // 9. serverTick: ensure totalTime initialized when progress==0 or totalTime<=0, and == -> >=
        if (!hasMethod(cn, "oalgo$v25_ensureTotalTime",
                "(Lquek/undergarden/block/entity/InfuserBlockEntity;Lnet/minecraft/world/item/crafting/RecipeHolder;)V")) {
            MethodNode mn = getMethod(cn, "serverTick",
                "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lquek/undergarden/block/entity/InfuserBlockEntity;)V");
            FieldInsnNode incProgress = null;
            JumpInsnNode cmp = null;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode f && f.getOpcode() == Opcodes.PUTFIELD
                        && f.name.equals("infusingProgress") && incProgress == null) {
                    incProgress = f;
                } else if (incProgress != null && n instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IF_ICMPNE) {
                    cmp = j;
                    break;
                }
            }
            require(incProgress != null && cmp != null, "InfuserBlockEntity.serverTick anchors");
            // Before infusingProgress++ insert ensureTotalTime(entity, recipe)
            AbstractInsnNode a3 = prevReal(incProgress.getPrevious());
            // walk back to `aload 3; dup; getfield infusingProgress; iconst_1; iadd; putfield`
            AbstractInsnNode startInc = a3;
            while (startInc != null && !(startInc instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 3)) {
                startInc = prevReal(startInc.getPrevious());
            }
            require(startInc != null, "InfuserBlockEntity.serverTick startInc");
            InsnList pre = new InsnList();
            pre.add(new VarInsnNode(Opcodes.ALOAD, 3));
            pre.add(new VarInsnNode(Opcodes.ALOAD, 9));
            pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$v25_ensureTotalTime",
                "(Lquek/undergarden/block/entity/InfuserBlockEntity;Lnet/minecraft/world/item/crafting/RecipeHolder;)V", false));
            mn.instructions.insertBefore(startInc, pre);
            cmp.setOpcode(Opcodes.IF_ICMPLT);

            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$v25_ensureTotalTime",
                "(Lquek/undergarden/block/entity/InfuserBlockEntity;Lnet/minecraft/world/item/crafting/RecipeHolder;)V",
                null, null);
            LabelNode lblSet = new LabelNode();
            LabelNode lblRet = new LabelNode();
            InsnList hi = h.instructions;
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "infusingProgress", "I"));
            hi.add(new JumpInsnNode(Opcodes.IFEQ, lblSet));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "infusingTotalTime", "I"));
            hi.add(new JumpInsnNode(Opcodes.IFGT, lblRet));
            hi.add(lblSet);
            hi.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "net/minecraft/world/item/crafting/RecipeHolder"}, 0, new Object[]{}));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeHolder",
                "value", "()Lnet/minecraft/world/item/crafting/Recipe;", false));
            hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "quek/undergarden/recipe/InfusingRecipe"));
            hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "quek/undergarden/recipe/InfusingRecipe",
                "infusingTime", "()I", true));
            hi.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "infusingTotalTime", "I"));
            hi.add(lblRet);
            hi.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "net/minecraft/world/item/crafting/RecipeHolder"}, 0, new Object[]{}));
            hi.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
            changed = true;
        }

        // 10. setChanged(): guard !isClientSide() && !state.equals(getBlockState())
        if (!hasMethod(cn, "oalgo$v25_syncState", "()V")) {
            MethodNode mn = getMethod(cn, "setChanged", "()V");
            AbstractInsnNode superCall = null;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m && m.getOpcode() == Opcodes.INVOKESPECIAL
                        && m.name.equals("setChanged")) {
                    superCall = n;
                    break;
                }
            }
            require(superCall != null, "InfuserBlockEntity.setChanged super");
            AbstractInsnNode beforeSuper = prevReal(superCall.getPrevious());
            require(beforeSuper instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0,
                "InfuserBlockEntity.setChanged aload 0 before super");
            AbstractInsnNode cur = mn.instructions.getFirst();
            while (cur != null && cur != beforeSuper) {
                AbstractInsnNode nx = cur.getNext();
                if (cur.getOpcode() >= 0) mn.instructions.remove(cur);
                cur = nx;
            }
            InsnList call = new InsnList();
            call.add(new VarInsnNode(Opcodes.ALOAD, 0));
            call.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$v25_syncState", "()V", false));
            mn.instructions.insertBefore(beforeSuper, call);

            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$v25_syncState", "()V", null, null);
            LabelNode lblRet = new LabelNode();
            InsnList hi = h.instructions;
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
            hi.add(new JumpInsnNode(Opcodes.IFNULL, lblRet));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
            hi.add(new JumpInsnNode(Opcodes.IFNE, lblRet));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getBlockState",
                "()Lnet/minecraft/world/level/block/state/BlockState;", false));
            hi.add(new VarInsnNode(Opcodes.ASTORE, 1));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hi.add(new FieldInsnNode(Opcodes.GETSTATIC, "quek/undergarden/block/InfuserBlock",
                "STATE", "Lnet/minecraft/world/level/block/state/properties/EnumProperty;"));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "calculateState",
                "()Lquek/undergarden/block/InfuserState;", false));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState",
                "setValue", "(Lnet/minecraft/world/level/block/state/properties/Property;Ljava/lang/Comparable;)Ljava/lang/Object;", false));
            hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/state/BlockState"));
            hi.add(new VarInsnNode(Opcodes.ASTORE, 2));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "equals", "(Ljava/lang/Object;)Z", false));
            hi.add(new JumpInsnNode(Opcodes.IFNE, lblRet));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getBlockPos", "()Lnet/minecraft/core/BlockPos;", false));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hi.add(new InsnNode(Opcodes.ICONST_3));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level",
                "setBlock", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;I)Z", false));
            hi.add(new InsnNode(Opcodes.POP));
            hi.add(lblRet);
            hi.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
            hi.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
            changed = true;
        }

        // 11. infuse(): preserve infusionMax and fix fuel consumption clamp
        if (!hasMethod(cn, "oalgo$v25_applyInfusion",
                "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/ItemStack;III)V")) {
            MethodNode mn = getMethod(cn, "infuse",
                "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/ItemStack;Lquek/undergarden/recipe/InfusingRecipe$SlotType;)V");
            AbstractInsnNode start = null;
            AbstractInsnNode end = null;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m && m.owner.equals("quek/undergarden/component/RogdoriumInfusion")
                        && m.name.equals("setInfusionAmount")) {
                    // Find preceding `aload 2; getstatic ROGDORIUM_INFUSION`
                    AbstractInsnNode p = n;
                    while (p != null && !(p instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 2)) {
                        p = prevReal(p.getPrevious());
                    }
                    start = p;
                }
                if (start != null && n instanceof MethodInsnNode m && m.owner.equals("net/minecraft/world/item/ItemStack")
                        && m.name.equals("shrink")) {
                    end = n;
                    break;
                }
            }
            require(start != null && end != null, "InfuserBlockEntity.infuse anchors");
            AbstractInsnNode after = end.getNext();
            AbstractInsnNode cur = start;
            while (cur != null && cur != after) {
                AbstractInsnNode nx = cur.getNext();
                if (cur.getOpcode() >= 0) mn.instructions.remove(cur);
                cur = nx;
            }
            InsnList call = new InsnList();
            call.add(new VarInsnNode(Opcodes.ALOAD, 2));
            call.add(new VarInsnNode(Opcodes.ALOAD, 5));
            call.add(new VarInsnNode(Opcodes.ILOAD, 7));
            call.add(new VarInsnNode(Opcodes.ILOAD, 8));
            call.add(new VarInsnNode(Opcodes.ILOAD, 9));
            call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$v25_applyInfusion",
                "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/ItemStack;III)V", false));
            mn.instructions.insertBefore(after, call);

            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$v25_applyInfusion",
                "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/ItemStack;III)V",
                null, null);
            InsnList hi = h.instructions;
            // newAmount = Math.clamp((long)fuelAmount * 600L + infusionAmount, 0, infusionMax)
            hi.add(new VarInsnNode(Opcodes.ILOAD, 4));
            hi.add(new InsnNode(Opcodes.I2L));
            hi.add(new LdcInsnNode(600L));
            hi.add(new InsnNode(Opcodes.LMUL));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 2));
            hi.add(new InsnNode(Opcodes.I2L));
            hi.add(new InsnNode(Opcodes.LADD));
            hi.add(new InsnNode(Opcodes.ICONST_0));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
            hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "clamp", "(JII)I", false));
            hi.add(new VarInsnNode(Opcodes.ISTORE, 5));
            // result.set(ROGDORIUM_INFUSION, new RogdoriumInfusion(newAmount, infusionMax))
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new FieldInsnNode(Opcodes.GETSTATIC, "quek/undergarden/registry/UGDataComponents",
                "ROGDORIUM_INFUSION", "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
            hi.add(new TypeInsnNode(Opcodes.NEW, "quek/undergarden/component/RogdoriumInfusion"));
            hi.add(new InsnNode(Opcodes.DUP));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 5));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
            hi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "quek/undergarden/component/RogdoriumInfusion",
                "<init>", "(II)V", false));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack",
                "set", "(Ljava/util/function/Supplier;Ljava/lang/Object;)Ljava/lang/Object;", false));
            hi.add(new InsnNode(Opcodes.POP));
            // needed = Math.max(1, Mth.ceil((infusionMax - infusionAmount) / 600.0F))
            hi.add(new InsnNode(Opcodes.ICONST_1));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 2));
            hi.add(new InsnNode(Opcodes.ISUB));
            hi.add(new InsnNode(Opcodes.I2F));
            hi.add(new LdcInsnNode(600.0F));
            hi.add(new InsnNode(Opcodes.FDIV));
            hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "ceil", "(F)I", false));
            hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
            hi.add(new VarInsnNode(Opcodes.ISTORE, 6));
            // rogdoriumSlot.shrink(Math.min(fuelAmount, needed))
            hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 4));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 6));
            hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack",
                "shrink", "(I)V", false));
            hi.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
            changed = true;
        }

        // 12. setItem(int, ItemStack, boolean): slot <= 2 instead of slot == 0
        {
            MethodNode mn = getMethod(cn, "setItem", "(ILnet/minecraft/world/item/ItemStack;Z)V");
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ILOAD && v.var == 1) {
                    AbstractInsnNode nx = nextReal(n.getNext());
                    if (nx instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNE) {
                        // Make sure it follows limitSize
                        AbstractInsnNode pr = prevReal(n.getPrevious());
                        if (pr instanceof MethodInsnNode m && m.name.equals("limitSize")) {
                            mn.instructions.insert(n, new InsnNode(Opcodes.ICONST_2));
                            j.setOpcode(Opcodes.IF_ICMPGT);
                            changed = true;
                            break;
                        }
                    }
                }
            }
        }
        return changed;
    }

    // 13. UthericInfectionEvents
    static boolean patchUthericInfectionEvents(ClassNode cn) {
        if (hasMethod(cn, "oalgo$v25_drainInfusion", "(Lnet/minecraft/world/item/ItemStack;)Z")) {
            return false;
        }
        for (String name : new String[]{"tickUthericInfection", "onEntityHit"}) {
            MethodNode mn = null;
            for (MethodNode m : cn.methods) {
                if (m.name.equals(name)) { mn = m; break; }
            }
            require(mn != null, "UthericInfectionEvents." + name);
            // Replace the getOrDefault(ROGDORIUM_INFUSION)...set(ROGDORIUM_INFUSION, setInfusionAmount(amt-1)) with helper
            AbstractInsnNode start = null;
            AbstractInsnNode end = null;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode f && f.name.equals("ROGDORIUM_INFUSION") && start == null) {
                    start = prevReal(n.getPrevious()); // aload armor
                } else if (start != null && n instanceof MethodInsnNode m && m.name.equals("setInfusionAmount")) {
                    // find following POP
                    AbstractInsnNode p = nextReal(n.getNext());
                    require(p instanceof MethodInsnNode ms && ms.name.equals("set"), name + " set after setInfusionAmount");
                    end = nextReal(p.getNext());
                    require(end.getOpcode() == Opcodes.POP, name + " pop after set");
                    break;
                }
            }
            require(start instanceof VarInsnNode && end != null, name + " infusion drain anchors");
            int armorVar = ((VarInsnNode) start).var;
            // Find the iinc <counter>, 1 right after POP
            AbstractInsnNode iincNode = nextReal(end.getNext());
            require(iincNode instanceof IincInsnNode ii && ii.incr == 1, name + " iinc after drain");
            int counterVar = ((IincInsnNode) iincNode).var;
            AbstractInsnNode after = iincNode.getNext();
            AbstractInsnNode cur = start;
            while (cur != null && cur != after) {
                AbstractInsnNode nx = cur.getNext();
                if (cur.getOpcode() >= 0) mn.instructions.remove(cur);
                cur = nx;
            }
            InsnList rep = new InsnList();
            rep.add(new VarInsnNode(Opcodes.ALOAD, armorVar));
            rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$v25_drainInfusion",
                "(Lnet/minecraft/world/item/ItemStack;)Z", false));
            rep.add(new VarInsnNode(Opcodes.ILOAD, counterVar));
            rep.add(new InsnNode(Opcodes.IADD));
            rep.add(new VarInsnNode(Opcodes.ISTORE, counterVar));
            mn.instructions.insertBefore(after, rep);
        }

        // Also in tickUthericInfection: clamp newInfection >= 0 and reset hits if < 20.0F
        MethodNode tick = null;
        for (MethodNode m : cn.methods) if (m.name.equals("tickUthericInfection")) tick = m;
        require(tick != null, "tickUthericInfection");
        AbstractInsnNode setLevelCall = null;
        for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.owner.equals("quek/undergarden/component/UndergardenData")
                    && m.name.equals("setInfectionLevel")) {
                setLevelCall = n;
                break;
            }
        }
        require(setLevelCall != null, "tickUthericInfection setInfectionLevel");
        tick.instructions.set(setLevelCall, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
            "oalgo$v25_updateInfection",
            "(Lquek/undergarden/component/UndergardenData;F)Lquek/undergarden/component/UndergardenData;", false));

        // Add helpers
        MethodNode h1 = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$v25_drainInfusion", "(Lnet/minecraft/world/item/ItemStack;)Z", null, null);
        LabelNode lblZero = new LabelNode();
        InsnList hi = h1.instructions;
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, "quek/undergarden/registry/UGDataComponents",
            "ROGDORIUM_INFUSION", "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, "quek/undergarden/component/RogdoriumInfusion",
            "DEFAULT", "Lquek/undergarden/component/RogdoriumInfusion;"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack",
            "getOrDefault", "(Ljava/util/function/Supplier;Ljava/lang/Object;)Ljava/lang/Object;", false));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "quek/undergarden/component/RogdoriumInfusion"));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 1));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "quek/undergarden/component/RogdoriumInfusion",
            "infusionAmount", "()I", false));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 2));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hi.add(new JumpInsnNode(Opcodes.IFLE, lblZero));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, "quek/undergarden/registry/UGDataComponents",
            "ROGDORIUM_INFUSION", "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
        hi.add(new TypeInsnNode(Opcodes.NEW, "quek/undergarden/component/RogdoriumInfusion"));
        hi.add(new InsnNode(Opcodes.DUP));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hi.add(new InsnNode(Opcodes.ICONST_1));
        hi.add(new InsnNode(Opcodes.ISUB));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "quek/undergarden/component/RogdoriumInfusion",
            "infusionMax", "()I", false));
        hi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "quek/undergarden/component/RogdoriumInfusion",
            "<init>", "(II)V", false));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack",
            "set", "(Ljava/util/function/Supplier;Ljava/lang/Object;)Ljava/lang/Object;", false));
        hi.add(new InsnNode(Opcodes.POP));
        hi.add(new InsnNode(Opcodes.ICONST_1));
        hi.add(new InsnNode(Opcodes.IRETURN));
        hi.add(lblZero);
        hi.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{
            "net/minecraft/world/item/ItemStack",
            "quek/undergarden/component/RogdoriumInfusion",
            Opcodes.INTEGER
        }, 0, new Object[]{}));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h1);

        MethodNode h2 = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$v25_updateInfection",
            "(Lquek/undergarden/component/UndergardenData;F)Lquek/undergarden/component/UndergardenData;",
            null, null);
        LabelNode lblKeepHits = new LabelNode();
        InsnList hi2 = h2.instructions;
        hi2.add(new InsnNode(Opcodes.FCONST_0));
        hi2.add(new VarInsnNode(Opcodes.FLOAD, 1));
        hi2.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(FF)F", false));
        hi2.add(new VarInsnNode(Opcodes.FSTORE, 2));
        hi2.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi2.add(new VarInsnNode(Opcodes.FLOAD, 2));
        hi2.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "quek/undergarden/component/UndergardenData",
            "setInfectionLevel", "(F)Lquek/undergarden/component/UndergardenData;", false));
        hi2.add(new VarInsnNode(Opcodes.ASTORE, 3));
        hi2.add(new VarInsnNode(Opcodes.FLOAD, 2));
        hi2.add(new LdcInsnNode(20.0F));
        hi2.add(new InsnNode(Opcodes.FCMPL));
        hi2.add(new JumpInsnNode(Opcodes.IFGE, lblKeepHits));
        hi2.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi2.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "quek/undergarden/component/UndergardenData",
            "uthericHits", "()I", false));
        hi2.add(new JumpInsnNode(Opcodes.IFEQ, lblKeepHits));
        hi2.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi2.add(new InsnNode(Opcodes.ICONST_0));
        hi2.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "quek/undergarden/component/UndergardenData",
            "setHits", "(I)Lquek/undergarden/component/UndergardenData;", false));
        hi2.add(new InsnNode(Opcodes.ARETURN));
        hi2.add(lblKeepHits);
        hi2.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
            "quek/undergarden/component/UndergardenData",
            Opcodes.FLOAT,
            Opcodes.FLOAT,
            "quek/undergarden/component/UndergardenData"
        }, 0, new Object[]{}));
        hi2.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi2.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h2);
        return true;
    }

    // 14. PurityEffect.applyEffectTick
    static boolean patchPurityEffect(ClassNode cn) {
        MethodNode mn = getMethod(cn, "applyEffectTick",
            "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/LivingEntity;I)Z");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.owner.equals("java/lang/Math") && m.name.equals("max")) {
                return false;
            }
        }
        AbstractInsnNode setLvl = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.name.equals("setInfectionLevel")) {
                setLvl = n;
                break;
            }
        }
        require(setLvl != null, "PurityEffect setInfectionLevel");
        InsnList clamp = new InsnList();
        clamp.add(new InsnNode(Opcodes.FCONST_0));
        clamp.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(FF)F", false));
        mn.instructions.insertBefore(setLvl, clamp);
        return true;
    }

    // 15. UndergardenCommonEvents.angerDenizensWhenCampfireIsBroken
    static boolean patchUndergardenCommonEvents(ClassNode cn) {
        if (hasMethod(cn, "oalgo$v25_triggerCampfire",
                "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/level/block/state/BlockState;)V")) {
            return false;
        }
        MethodNode mn = getMethod(cn, "angerDenizensWhenCampfireIsBroken",
            "(Lnet/neoforged/neoforge/event/level/block/BreakBlockEvent;)V");
        AbstractInsnNode start = null;
        AbstractInsnNode end = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && f.name.equals("DENIZEN_CAMPFIRE_DESTROYED")) {
                start = n;
            } else if (start != null && n instanceof MethodInsnNode m
                    && m.owner.equals("quek/undergarden/criterion/DenizenCampfireDestroyedTrigger")
                    && m.name.equals("trigger")) {
                end = n;
                break;
            }
        }
        require(start != null && end != null, "angerDenizensWhenCampfireIsBroken trigger");
        AbstractInsnNode after = end.getNext();
        AbstractInsnNode cur = start;
        while (cur != null && cur != after) {
            AbstractInsnNode nx = cur.getNext();
            if (cur.getOpcode() >= 0) mn.instructions.remove(cur);
            cur = nx;
        }
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/level/block/BreakBlockEvent",
            "getPlayer", "()Lnet/minecraft/world/entity/player/Player;", false));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/level/block/BreakBlockEvent",
            "getState", "()Lnet/minecraft/world/level/block/state/BlockState;", false));
        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$v25_triggerCampfire",
            "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/level/block/state/BlockState;)V", false));
        mn.instructions.insertBefore(after, rep);

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$v25_triggerCampfire",
            "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/level/block/state/BlockState;)V",
            null, null);
        LabelNode lblRet = new LabelNode();
        InsnList hi = h.instructions;
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerPlayer"));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lblRet));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, "quek/undergarden/registry/UGCriteria",
            "DENIZEN_CAMPFIRE_DESTROYED", "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/registries/DeferredHolder",
            "get", "()Ljava/lang/Object;", false));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "quek/undergarden/criterion/DenizenCampfireDestroyedTrigger"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerPlayer"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "quek/undergarden/criterion/DenizenCampfireDestroyedTrigger",
            "trigger", "(Lnet/minecraft/server/level/ServerPlayer;Lnet/minecraft/world/level/block/state/BlockState;)V", false));
        hi.add(lblRet);
        hi.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{
            "net/minecraft/world/entity/player/Player",
            "net/minecraft/world/level/block/state/BlockState"
        }, 0, new Object[]{}));
        hi.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h);
        return true;
    }

    // 16. CloggrumShieldSpecialRenderer.submit
    static boolean patchCloggrumShield(ClassNode cn) {
        MethodNode mn = getMethod(cn, "submit",
            "(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;IIZI)V");
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.owner.equals("net/minecraft/client/resources/model/sprite/SpriteId")
                    && m.name.equals("texture")) {
                m.name = "atlasLocation";
                changed = true;
            } else if (n instanceof MethodInsnNode m && m.owner.equals("net/minecraft/client/renderer/rendertype/RenderTypes")
                    && m.name.equals("entitySolid")) {
                m.name = "entitySolidGlint";
                changed = true;
            } else if (n.getOpcode() == Opcodes.ACONST_NULL) {
                AbstractInsnNode nx = nextReal(n.getNext());
                AbstractInsnNode nx2 = nx != null ? nextReal(nx.getNext()) : null;
                if (nx2 instanceof MethodInsnNode m && m.name.equals("submitModel")) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    rep.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "sprites",
                        "Lnet/minecraft/client/resources/model/sprite/SpriteGetter;"));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 7));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                        "net/minecraft/client/resources/model/sprite/SpriteGetter",
                        "get", "(Lnet/minecraft/client/resources/model/sprite/SpriteId;)Lnet/minecraft/client/renderer/texture/TextureAtlasSprite;", true));
                    mn.instructions.insertBefore(n, rep);
                    mn.instructions.remove(n);
                    changed = true;
                }
            }
        }
        return changed;
    }

    // 17. SmogstemTrunkPlacer.placeTrunk
    static boolean patchSmogstemTrunkPlacer(ClassNode cn) {
        MethodNode mn = getMethod(cn, "placeTrunk",
            "(Lnet/minecraft/world/level/WorldGenLevel;Ljava/util/function/BiConsumer;Lnet/minecraft/util/RandomSource;ILnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/levelgen/feature/TreeFeature;)Ljava/util/List;");
        boolean changed = false;
        // (a) iload 7; i2f; invokestatic Mth.ceil -> fload 10; invokestatic Mth.ceil
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ILOAD && v.var == 7) {
                AbstractInsnNode n1 = nextReal(n.getNext());
                AbstractInsnNode n2 = n1 != null ? nextReal(n1.getNext()) : null;
                if (n1 != null && n1.getOpcode() == Opcodes.I2F
                        && n2 instanceof MethodInsnNode m && m.owner.equals("net/minecraft/util/Mth") && m.name.equals("ceil")) {
                    mn.instructions.set(n, new VarInsnNode(Opcodes.FLOAD, 10));
                    mn.instructions.remove(n1);
                    changed = true;
                    break;
                }
            }
        }
        // (b) Second placeLog inside `if (y != 0 && l > 1)`: iload 9 -> iload 9; ineg
        int placeLogCount = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.name.equals("placeLog")) {
                placeLogCount++;
                if (placeLogCount == 2) {
                    // Walk back to `pos.offset(i1, y, j1)`
                    AbstractInsnNode p = prevReal(n.getPrevious()); // aload 6
                    p = prevReal(p.getPrevious()); // invokevirtual offset
                    require(p instanceof MethodInsnNode off && off.name.equals("offset"), "Smogstem second offset");
                    AbstractInsnNode j1 = prevReal(p.getPrevious()); // iload 14
                    AbstractInsnNode yNode = prevReal(j1.getPrevious()); // iload 9 (or ineg if already patched)
                    if (yNode.getOpcode() == Opcodes.INEG) {
                        break;
                    }
                    require(yNode instanceof VarInsnNode v && v.getOpcode() == Opcodes.ILOAD && v.var == 9,
                        "Smogstem second placeLog y var 9");
                    mn.instructions.insert(yNode, new InsnNode(Opcodes.INEG));
                    changed = true;
                    break;
                }
            }
        }
        require(placeLogCount == 2, "Smogstem found 2 placeLog calls");
        return changed;
    }

    // 18. AncientRootFeature.{place,rootState}
    static boolean patchAncientRootFeature(ClassNode cn) {
        boolean changed = false;
        if (!hasMethod(cn, "oalgo$v25_setIfAir",
                "(Lnet/minecraft/world/level/WorldGenLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)V")) {
            MethodNode mn = getMethod(cn, "place",
                "(Lnet/minecraft/world/level/WorldGenLevel;Lnet/minecraft/world/level/chunk/ChunkGenerator;Lnet/minecraft/util/RandomSource;Lnet/minecraft/core/BlockPos;)Z");
            // Rewrite every setBlock(target, state, 2) -> oalgo$v25_setIfAir(level, pos, target, state)
            // First find `aload 1; aload 5; aload 0` etc. Safer: replace each setBlock call's preceding iconst_2 and insert origin after level load.
            List<MethodInsnNode> calls = new ArrayList<>();
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m && m.owner.equals("net/minecraft/world/level/WorldGenLevel")
                        && m.name.equals("setBlock")) {
                    calls.add(m);
                }
            }
            require(calls.size() == 9, "AncientRootFeature 9 setBlock calls, found " + calls.size());
            for (MethodInsnNode call : calls) {
                // Find the matching `aload 1` starting this setBlock arg list
                AbstractInsnNode p = prevReal(call.getPrevious());
                require(p.getOpcode() == Opcodes.ICONST_2, "AncientRootFeature iconst_2");
                mn.instructions.remove(p);
                // Walk back to `aload 1` before target (stack: level, pos, state)
                AbstractInsnNode cur = call.getPrevious();
                AbstractInsnNode aload1 = null;
                while (cur != null) {
                    if (cur instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 1) {
                        aload1 = cur;
                        break;
                    }
                    cur = cur.getPrevious();
                }
                require(aload1 != null, "AncientRootFeature aload 1");
                mn.instructions.insert(aload1, new VarInsnNode(Opcodes.ALOAD, 4));
                AbstractInsnNode popNode = nextReal(call.getNext());
                mn.instructions.set(call, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                    "oalgo$v25_setIfAir",
                    "(Lnet/minecraft/world/level/WorldGenLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)V", false));
                if (popNode != null && popNode.getOpcode() == Opcodes.POP) mn.instructions.remove(popNode);
            }
            // Add horizontal bounds check right after `isOutsideBuildHeight` check (before first setIfAir)
            AbstractInsnNode firstSet = null;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m && m.name.equals("oalgo$v25_setIfAir")) {
                    firstSet = n;
                    break;
                }
            }
            // Find `iconst_1; ireturn` right before firstSet
            AbstractInsnNode iret = prevReal(firstSet.getPrevious());
            while (iret != null && iret.getOpcode() != Opcodes.IRETURN) iret = prevReal(iret.getPrevious());
            require(iret != null, "AncientRootFeature ireturn inside outsideBuildHeight");
            AbstractInsnNode afterIret = iret.getNext();
            LabelNode lblInBounds = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 4));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 5));
            guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$v25_inWalkBounds",
                "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;)Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFNE, lblInBounds));
            guard.add(new InsnNode(Opcodes.ICONST_1));
            guard.add(new InsnNode(Opcodes.IRETURN));
            guard.add(lblInBounds);
            guard.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
                cn.name,
                "net/minecraft/world/level/WorldGenLevel",
                "net/minecraft/world/level/chunk/ChunkGenerator",
                "net/minecraft/util/RandomSource",
                "net/minecraft/core/BlockPos",
                "net/minecraft/core/BlockPos$MutableBlockPos",
                "net/minecraft/core/BlockPos$MutableBlockPos"
            }, 0, new Object[]{}));
            // Insert before `aload 1` of the first setIfAir
            AbstractInsnNode target = afterIret;
            while (target != null && target.getOpcode() < 0) target = target.getNext();
            mn.instructions.insertBefore(target, guard);

            // Helpers
            MethodNode h1 = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$v25_setIfAir",
                "(Lnet/minecraft/world/level/WorldGenLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)V",
                null, null);
            LabelNode lblSkip = new LabelNode();
            InsnList hi = h1.instructions;
            hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
            hi.add(new InsnNode(Opcodes.ISUB));
            hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(I)I", false));
            hi.add(new IntInsnNode(Opcodes.BIPUSH, 11));
            hi.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lblSkip));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
            hi.add(new InsnNode(Opcodes.ISUB));
            hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(I)I", false));
            hi.add(new IntInsnNode(Opcodes.BIPUSH, 11));
            hi.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lblSkip));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/WorldGenLevel",
                "isEmptyBlock", "(Lnet/minecraft/core/BlockPos;)Z", true));
            hi.add(new JumpInsnNode(Opcodes.IFEQ, lblSkip));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
            hi.add(new InsnNode(Opcodes.ICONST_2));
            hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/WorldGenLevel",
                "setBlock", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;I)Z", true));
            hi.add(new InsnNode(Opcodes.POP));
            hi.add(lblSkip);
            hi.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
                "net/minecraft/world/level/WorldGenLevel",
                "net/minecraft/core/BlockPos",
                "net/minecraft/core/BlockPos",
                "net/minecraft/world/level/block/state/BlockState"
            }, 0, new Object[]{}));
            hi.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h1);

            MethodNode h2 = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$v25_inWalkBounds",
                "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;)Z",
                null, null);
            LabelNode lblFalse = new LabelNode();
            InsnList hi2 = h2.instructions;
            hi2.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hi2.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
            hi2.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi2.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
            hi2.add(new InsnNode(Opcodes.ISUB));
            hi2.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(I)I", false));
            hi2.add(new IntInsnNode(Opcodes.BIPUSH, 10));
            hi2.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lblFalse));
            hi2.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hi2.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
            hi2.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi2.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
            hi2.add(new InsnNode(Opcodes.ISUB));
            hi2.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(I)I", false));
            hi2.add(new IntInsnNode(Opcodes.BIPUSH, 10));
            hi2.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lblFalse));
            hi2.add(new InsnNode(Opcodes.ICONST_1));
            hi2.add(new InsnNode(Opcodes.IRETURN));
            hi2.add(lblFalse);
            hi2.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{
                "net/minecraft/core/BlockPos", "net/minecraft/core/BlockPos"
            }, 0, new Object[]{}));
            hi2.add(new InsnNode(Opcodes.ICONST_0));
            hi2.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h2);
            changed = true;
        }
        // rootState: guard rogdoricProbability <= 0
        {
            MethodNode rs = getMethod(cn, "rootState", "(Lnet/minecraft/util/RandomSource;)Lnet/minecraft/world/level/block/state/BlockState;");
            boolean already = false;
            for (AbstractInsnNode n = rs.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFLE) {
                    already = true;
                    break;
                }
            }
            if (!already) {
                LabelNode lblPlain = null;
                for (AbstractInsnNode n = rs.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNE) {
                        lblPlain = j.label;
                        break;
                    }
                }
                require(lblPlain != null, "AncientRootFeature.rootState IFNE label");
                InsnList pre = new InsnList();
                pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
                pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "config",
                    "Lquek/undergarden/world/gen/feature/config/AncientRootConfiguration;"));
                pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                    "quek/undergarden/world/gen/feature/config/AncientRootConfiguration",
                    "rogdoricProbability", "()I", false));
                pre.add(new JumpInsnNode(Opcodes.IFLE, lblPlain));
                rs.instructions.insert(pre);
                changed = true;
            }
        }
        return changed;
    }

    // 19. SmogVentFeature.place
    static boolean patchSmogVentFeature(ClassNode cn) {
        MethodNode mn = getMethod(cn, "place",
            "(Lnet/minecraft/world/level/WorldGenLevel;Lnet/minecraft/world/level/chunk/ChunkGenerator;Lnet/minecraft/util/RandomSource;Lnet/minecraft/core/BlockPos;)Z");
        boolean changed = false;
        // (a) pos.getY() > 2 -> pos.getY() > level.getMinY() + 2
        boolean hasGetMinY = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.name.equals("getMinY")) {
                hasGetMinY = true;
                break;
            }
        }
        if (!hasGetMinY) for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ICONST_2) {
                AbstractInsnNode nx = nextReal(n.getNext());
                if (nx instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IF_ICMPLE) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/WorldGenLevel",
                        "getMinY", "()I", true));
                    rep.add(new InsnNode(Opcodes.ICONST_2));
                    rep.add(new InsnNode(Opcodes.IADD));
                    mn.instructions.insertBefore(n, rep);
                    mn.instructions.remove(n);
                    changed = true;
                    break;
                }
            }
        }
        // (b) Shift pos = pos.above(random.nextInt(4)) BEFORE checking isEmptyBlock(pos.above(7))
        AbstractInsnNode checkAbove7Start = null;
        AbstractInsnNode checkAbove7End = null;
        AbstractInsnNode shiftStart = null;
        AbstractInsnNode shiftEnd = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof IntInsnNode iin && iin.operand == 7 && checkAbove7Start == null) {
                // `aload 1; aload 4; bipush 7; invokevirtual above; isEmptyBlock; ifne; iconst_0; ireturn`
                AbstractInsnNode p = prevReal(n.getPrevious()); // aload 4
                checkAbove7Start = prevReal(p.getPrevious()); // aload 1
                AbstractInsnNode q = n;
                while (q != null && q.getOpcode() != Opcodes.IRETURN) q = nextReal(q.getNext());
                checkAbove7End = q;
            } else if (checkAbove7End != null && n.getOpcode() == Opcodes.ICONST_4 && shiftStart == null) {
                AbstractInsnNode p = prevReal(n.getPrevious()); // aload 3
                shiftStart = prevReal(p.getPrevious()); // aload 4
                AbstractInsnNode q = n;
                while (q != null && !(q instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE && v.var == 4)) {
                    q = nextReal(q.getNext());
                }
                shiftEnd = q;
                break;
            }
        }
        if (checkAbove7Start != null && checkAbove7End != null && shiftStart != null && shiftEnd != null) {
            // Check order: if checkAbove7 comes before shift, move shift before checkAbove7
            boolean checkBeforeShift = false;
            for (AbstractInsnNode n = checkAbove7End; n != null; n = n.getNext()) {
                if (n == shiftStart) { checkBeforeShift = true; break; }
            }
            if (checkBeforeShift) {
                List<AbstractInsnNode> shiftNodes = new ArrayList<>();
                AbstractInsnNode cur = shiftStart;
                while (true) {
                    shiftNodes.add(cur);
                    if (cur == shiftEnd) break;
                    cur = cur.getNext();
                }
                for (AbstractInsnNode s : shiftNodes) mn.instructions.remove(s);
                for (AbstractInsnNode s : shiftNodes) mn.instructions.insertBefore(checkAbove7Start, s);
                changed = true;
            }
        }
        // (c) Move SMOG_VENT setBlock out of inner loop (remove inner setBlock, place once at k1 = j - 1)
        FieldInsnNode smogField = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && f.owner.equals("quek/undergarden/registry/UGBlocks")
                    && f.name.equals("SMOG_VENT")) {
                smogField = f;
                break;
            }
        }
        require(smogField != null, "SmogVentFeature SMOG_VENT");
        AbstractInsnNode prevSmog = prevReal(smogField.getPrevious());
        boolean alreadyMoved = prevSmog instanceof MethodInsnNode pm && pm.name.equals("above");
        if (!alreadyMoved) {
            AbstractInsnNode p = prevReal(smogField.getPrevious()); // aload 15
            p = prevReal(p.getPrevious()); // aload 1
            AbstractInsnNode callStart = prevReal(p.getPrevious()); // aload 0
            AbstractInsnNode callEnd = smogField;
            while (callEnd != null && !(callEnd instanceof MethodInsnNode m && m.name.equals("setBlock"))) {
                callEnd = nextReal(callEnd.getNext());
            }
            require(callEnd != null, "SmogVentFeature SMOG_VENT setBlock");
            // Remove inner setBlock
            AbstractInsnNode cur = callStart;
            AbstractInsnNode after = callEnd.getNext();
            while (cur != null && cur != after) {
                AbstractInsnNode nx = cur.getNext();
                if (cur.getOpcode() >= 0) mn.instructions.remove(cur);
                cur = nx;
            }
            // Insert single setBlock(level, pos.above(7), SMOG_VENT.defaultBlockState()) right before `iload 6; iconst_1; isub; istore 7`
            AbstractInsnNode k1Start = null;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ILOAD && v.var == 6) {
                    AbstractInsnNode n1 = nextReal(n.getNext());
                    AbstractInsnNode n2 = n1 != null ? nextReal(n1.getNext()) : null;
                    AbstractInsnNode n3 = n2 != null ? nextReal(n2.getNext()) : null;
                    if (n1 != null && n1.getOpcode() == Opcodes.ICONST_1
                            && n2 != null && n2.getOpcode() == Opcodes.ISUB
                            && n3 instanceof VarInsnNode v3 && v3.getOpcode() == Opcodes.ISTORE && v3.var == 7) {
                        k1Start = n;
                        break;
                    }
                }
            }
            require(k1Start != null, "SmogVentFeature k1 = j - 1");
            InsnList single = new InsnList();
            single.add(new VarInsnNode(Opcodes.ALOAD, 0));
            single.add(new VarInsnNode(Opcodes.ALOAD, 1));
            single.add(new VarInsnNode(Opcodes.ALOAD, 4));
            single.add(new IntInsnNode(Opcodes.BIPUSH, 7));
            single.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "above", "(I)Lnet/minecraft/core/BlockPos;", false));
            single.add(new FieldInsnNode(Opcodes.GETSTATIC, "quek/undergarden/registry/UGBlocks",
                "SMOG_VENT", "Lnet/neoforged/neoforge/registries/DeferredBlock;"));
            single.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/registries/DeferredBlock",
                "get", "()Ljava/lang/Object;", false));
            single.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/Block"));
            single.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/Block",
                "defaultBlockState", "()Lnet/minecraft/world/level/block/state/BlockState;", false));
            single.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "setBlock",
                "(Lnet/minecraft/world/level/LevelWriter;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)V", false));
            mn.instructions.insertBefore(k1Start, single);
            changed = true;
        }
        return changed;
    }

    // 20. SmogVentBlock.updateShape: state.is(WATER) -> neighborState.is(WATER)
    static boolean patchSmogVentBlock(ClassNode cn) {
        MethodNode mn = getMethod(cn, "updateShape",
            "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/LevelReader;Lnet/minecraft/world/level/ScheduledTickAccess;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/util/RandomSource;)Lnet/minecraft/world/level/block/state/BlockState;");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && f.owner.equals("net/minecraft/world/level/block/Blocks")
                    && f.name.equals("WATER")) {
                AbstractInsnNode p = prevReal(n.getPrevious());
                require(p instanceof VarInsnNode && p.getOpcode() == Opcodes.ALOAD, "SmogVentBlock aload state");
                VarInsnNode v = (VarInsnNode) p;
                if (v.var == 1) {
                    v.var = 7;
                    return true;
                }
                return false;
            }
        }
        throw new IllegalStateException("Anchor failed: SmogVentBlock.updateShape WATER");
    }

    // 21. ThornreedBlock.randomTick: delete trailing level.setBlock(pos, ..., 260)
    static boolean patchThornreedBlock(ClassNode cn) {
        MethodNode mn = getMethod(cn, "randomTick",
            "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/util/RandomSource;)V");
        AbstractInsnNode sipush260 = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof IntInsnNode iin && iin.getOpcode() == Opcodes.SIPUSH && iin.operand == 260) {
                sipush260 = n;
                break;
            }
        }
        if (sipush260 == null) return false;
        AbstractInsnNode start = sipush260;
        while (start != null && !(start instanceof MethodInsnNode m && m.name.equals("fireCropGrowPost"))) {
            start = prevReal(start.getPrevious());
        }
        require(start != null, "ThornreedBlock fireCropGrowPost");
        AbstractInsnNode end = sipush260;
        while (end != null && end.getOpcode() != Opcodes.POP) end = nextReal(end.getNext());
        require(end != null, "ThornreedBlock pop after setBlock 260");
        AbstractInsnNode cur = start.getNext();
        AbstractInsnNode after = end.getNext();
        while (cur != null && cur != after) {
            AbstractInsnNode nx = cur.getNext();
            if (cur.getOpcode() >= 0) mn.instructions.remove(cur);
            cur = nx;
        }
        return true;
    }

    // 22. SpreadingDeepturfBlock.performBonemeal: roll deepturfOrShimmerweed once into local 10
    static boolean patchSpreadingDeepturfBlock(ClassNode cn) {
        MethodNode mn = getMethod(cn, "performBonemeal",
            "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/util/RandomSource;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/block/BonemealSource;)V");
        List<MethodInsnNode> calls = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.owner.equals(cn.name) && m.name.equals("deepturfOrShimmerweed")) {
                calls.add(m);
            }
        }
        if (calls.size() == 1) return false;
        require(calls.size() == 4, "SpreadingDeepturfBlock 4 deepturfOrShimmerweed calls, found " + calls.size());
        // Insert `aload 2; invokestatic deepturfOrShimmerweed; astore 10` right after `astore 9` (blockstate2)
        AbstractInsnNode astore9 = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE && v.var == 9) {
                astore9 = n; // last astore 9 is blockstate2 (first was int istore 9)
            }
        }
        require(astore9 != null, "SpreadingDeepturfBlock astore 9");
        InsnList roll = new InsnList();
        roll.add(new VarInsnNode(Opcodes.ALOAD, 2));
        roll.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "deepturfOrShimmerweed",
            "(Lnet/minecraft/util/RandomSource;)Lnet/minecraft/world/level/block/state/BlockState;", false));
        roll.add(new VarInsnNode(Opcodes.ASTORE, 10));
        mn.instructions.insert(astore9, roll);
        // Append local 10 (BlockState) to any FrameNode inside the block between astore 10 and the last call
        AbstractInsnNode lastCall = calls.get(calls.size() - 1);
        for (AbstractInsnNode n = astore9.getNext(); n != null && n != lastCall; n = n.getNext()) {
            if (n instanceof FrameNode fn && fn.local != null && fn.local.size() == 10) {
                fn.local = new ArrayList<>(fn.local);
                fn.local.add("net/minecraft/world/level/block/state/BlockState");
            }
        }
        for (MethodInsnNode c : calls) {
            AbstractInsnNode arg = prevReal(c.getPrevious());
            require(arg instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 2,
                "SpreadingDeepturfBlock aload 2 before deepturfOrShimmerweed");
            mn.instructions.remove(arg);
            mn.instructions.set(c, new VarInsnNode(Opcodes.ALOAD, 10));
        }
        return true;
    }

    // 23. UtheriumCrystalFeature$LargeCrystal.placeBlocks: break if isOutsideBuildHeight(pos)
    static boolean patchUtheriumCrystal(ClassNode cn) {
        MethodNode mn = getMethod(cn, "placeBlocks",
            "(Lnet/minecraft/world/level/WorldGenLevel;Lnet/minecraft/util/RandomSource;)V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.name.equals("isOutsideBuildHeight")) {
                return false;
            }
        }
        // Find `iload 10; iload 6; if_icmpge L; aload 7; getY; iload 9; if_icmpge L`
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ILOAD && v.var == 9) {
                AbstractInsnNode nx = nextReal(n.getNext());
                if (nx instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IF_ICMPGE) {
                    InsnList guard = new InsnList();
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 7));
                    guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/WorldGenLevel",
                        "isOutsideBuildHeight", "(Lnet/minecraft/core/BlockPos;)Z", true));
                    guard.add(new JumpInsnNode(Opcodes.IFNE, j.label));
                    mn.instructions.insert(j, guard);
                    return true;
                }
            }
        }
        throw new IllegalStateException("Anchor failed: UtheriumCrystalFeature$LargeCrystal.placeBlocks");
    }

    // 24. Muncher.aiStep: (horizontalCollision || verticalCollision) && canEntityGrief
    static boolean patchMuncher(ClassNode cn) {
        MethodNode mn = getMethod(cn, "aiStep", "()V");
        FieldInsnNode horiz = null;
        JumpInsnNode horizIfne = null;
        JumpInsnNode griefIfeq = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && f.name.equals("horizontalCollision")) {
                horiz = f;
                horizIfne = (JumpInsnNode) nextReal(f.getNext());
            } else if (horizIfne != null && n instanceof MethodInsnNode m && m.name.equals("canEntityGrief")) {
                griefIfeq = (JumpInsnNode) nextReal(n.getNext());
                break;
            }
        }
        require(horiz != null && horizIfne != null && griefIfeq != null, "Muncher.aiStep anchors");
        // Check if already patched (horizIfne jumps to label before canEntityGrief)
        AbstractInsnNode afterIfne = nextReal(horizIfne.label.getNext());
        if (afterIfne instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 1) {
            return false;
        }
        // Before `aload 1; aload 0; invokestatic canEntityGrief` place new label L_grief and retarget horizIfne there
        AbstractInsnNode aload0 = prevReal(griefIfeq.getPrevious()); // canEntityGrief
        aload0 = prevReal(aload0.getPrevious()); // aload 0
        AbstractInsnNode aload1 = prevReal(aload0.getPrevious()); // aload 1
        require(aload1 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 1,
            "Muncher.aiStep aload 1 before canEntityGrief");
        LabelNode lblGrief = new LabelNode();
        mn.instructions.insertBefore(aload1, lblGrief);
        mn.instructions.insert(lblGrief, new FrameNode(Opcodes.F_NEW, 3, new Object[]{
            cn.name,
            "net/minecraft/server/level/ServerLevel",
            "net/minecraft/world/level/Level"
        }, 0, new Object[]{}));
        horizIfne.label = lblGrief;
        return true;
    }

    // 25. ForgottenGuardian.isImmobile: difficulty == PEACEFUL || super.isImmobile()
    static boolean patchForgottenGuardian(ClassNode cn) {
        MethodNode mn = getMethod(cn, "isImmobile", "()Z");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && f.name.equals("PEACEFUL")) {
                AbstractInsnNode j = nextReal(n.getNext());
                require(j instanceof JumpInsnNode, "ForgottenGuardian jump after PEACEFUL");
                JumpInsnNode jn = (JumpInsnNode) j;
                AbstractInsnNode tgt = nextReal(jn.label.getNext());
                if (jn.getOpcode() == Opcodes.IF_ACMPEQ && tgt != null && tgt.getOpcode() == Opcodes.ICONST_1) {
                    return false;
                }
                require(jn.getOpcode() == Opcodes.IF_ACMPEQ, "ForgottenGuardian IF_ACMPEQ");
                // Replace whole body cleanly: return difficulty == PEACEFUL || super.isImmobile();
                mn.instructions.clear();
                mn.tryCatchBlocks.clear();
                LabelNode lblTrue = new LabelNode();
                LabelNode lblFalse = new LabelNode();
                InsnList il = mn.instructions;
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "level", "()Lnet/minecraft/world/level/Level;", false));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getDifficulty", "()Lnet/minecraft/world/Difficulty;", false));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/Difficulty", "PEACEFUL", "Lnet/minecraft/world/Difficulty;"));
                il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lblTrue));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/entity/monster/Monster", "isImmobile", "()Z", false));
                il.add(new JumpInsnNode(Opcodes.IFEQ, lblFalse));
                il.add(lblTrue);
                il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new InsnNode(Opcodes.IRETURN));
                il.add(lblFalse);
                il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new InsnNode(Opcodes.IRETURN));
                return true;
            }
        }
        throw new IllegalStateException("Anchor failed: ForgottenGuardian.isImmobile");
    }

    // 26. Dweller.mobInteract: guard convertTo with !isClientSide() and consume(1, player)
    static boolean patchDwellerClean(ClassNode cn) {
        MethodNode mn = getMethod(cn, "mobInteract",
            "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;)Lnet/minecraft/world/InteractionResult;");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.owner.equals("net/minecraft/world/item/ItemStack")
                    && m.name.equals("consume")) {
                return false;
            }
        }
        AbstractInsnNode conv = null;
        AbstractInsnNode shrink = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.name.equals("convertTo")) {
                conv = n;
            } else if (conv != null && n instanceof MethodInsnNode m && m.name.equals("shrink")) {
                shrink = n;
                break;
            }
        }
        require(conv != null && shrink != null, "Dweller.mobInteract convertTo/shrink");
        AbstractInsnNode start = conv;
        while (start != null && !(start instanceof FieldInsnNode f && f.name.equals("GREATER_DWELLER"))) {
            start = prevReal(start.getPrevious());
        }
        require(start != null, "Dweller GREATER_DWELLER");
        start = prevReal(start.getPrevious()); // aload 0
        require(start instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0, "Dweller aload 0");
        AbstractInsnNode retSuccess = nextReal(shrink.getNext());
        // Insert !isClientSide() check jumping to retSuccess (stack empty, locals: 0=Dweller,1=Player,2=Hand,3=ItemStack,4=int)
        LabelNode lblSkip = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "level", "()Lnet/minecraft/world/level/Level;", false));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lblSkip));
        mn.instructions.insertBefore(start, guard);
        mn.instructions.insertBefore(retSuccess, lblSkip);
        mn.instructions.insert(lblSkip, new FrameNode(Opcodes.F_NEW, 5, new Object[]{
            cn.name,
            "net/minecraft/world/entity/player/Player",
            "net/minecraft/world/InteractionHand",
            "net/minecraft/world/item/ItemStack",
            Opcodes.INTEGER
        }, 0, new Object[]{}));
        // Replace shrink(1) with consume(1, player)
        mn.instructions.insertBefore(shrink, new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.set(shrink, new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/minecraft/world/item/ItemStack", "consume", "(ILnet/minecraft/world/entity/LivingEntity;)V", false));
        return true;
    }

    // 27a. Boomgourd.explode: respect GameRules.TNT_EXPLODES
    static boolean patchBoomgourd(ClassNode cn) {
        MethodNode mn = getMethod(cn, "explode", "()V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && f.name.equals("TNT_EXPLODES")) {
                return false;
            }
        }
        LabelNode lblGo = new LabelNode();
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "level", "()Lnet/minecraft/world/level/Level;", false));
        pre.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerLevel"));
        pre.add(new JumpInsnNode(Opcodes.IFEQ, lblGo)); // wait: if NOT server, return!
        // Fix: invert properly with lblRet
        mn.instructions.insert(new InsnNode(Opcodes.NOP)); // dummy, build cleanly below
        pre.clear();
        LabelNode lblRet = new LabelNode();
        LabelNode lblOk = new LabelNode();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "level", "()Lnet/minecraft/world/level/Level;", false));
        pre.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerLevel"));
        pre.add(new JumpInsnNode(Opcodes.IFEQ, lblRet));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "level", "()Lnet/minecraft/world/level/Level;", false));
        pre.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerLevel"));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel",
            "getGameRules", "()Lnet/minecraft/world/level/gamerules/GameRules;", false));
        pre.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/gamerules/GameRules",
            "TNT_EXPLODES", "Lnet/minecraft/world/level/gamerules/GameRule;"));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/gamerules/GameRules",
            "get", "(Lnet/minecraft/world/level/gamerules/GameRule;)Ljava/lang/Object;", false));
        pre.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        pre.add(new JumpInsnNode(Opcodes.IFNE, lblOk));
        pre.add(lblRet);
        pre.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
        pre.add(new InsnNode(Opcodes.RETURN));
        pre.add(lblOk);
        pre.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
        mn.instructions.remove(mn.instructions.getFirst()); // remove NOP
        mn.instructions.insert(pre);
        return true;
    }

    // 27b. BoomgourdBlock.{onCaughtFire, useItemOn}
    static boolean patchBoomgourdBlock(ClassNode cn) {
        boolean changed = false;
        // onCaughtFire(5-arg): check GameRules.TNT_EXPLODES on ServerLevel
        {
            MethodNode mn = getMethod(cn, "onCaughtFire",
                "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;Lnet/minecraft/world/entity/LivingEntity;)Z");
            boolean already = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode f && f.name.equals("TNT_EXPLODES")) {
                    already = true;
                    break;
                }
            }
            if (!already) {
                LabelNode lblOk = new LabelNode();
                InsnList pre = new InsnList();
                pre.add(new VarInsnNode(Opcodes.ALOAD, 2));
                pre.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerLevel"));
                pre.add(new JumpInsnNode(Opcodes.IFEQ, lblOk));
                pre.add(new VarInsnNode(Opcodes.ALOAD, 2));
                pre.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerLevel"));
                pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel",
                    "getGameRules", "()Lnet/minecraft/world/level/gamerules/GameRules;", false));
                pre.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/gamerules/GameRules",
                    "TNT_EXPLODES", "Lnet/minecraft/world/level/gamerules/GameRule;"));
                pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/gamerules/GameRules",
                    "get", "(Lnet/minecraft/world/level/gamerules/GameRule;)Ljava/lang/Object;", false));
                pre.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
                pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
                pre.add(new JumpInsnNode(Opcodes.IFNE, lblOk));
                pre.add(new InsnNode(Opcodes.ICONST_0));
                pre.add(new InsnNode(Opcodes.IRETURN));
                pre.add(lblOk);
                pre.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
                    cn.name,
                    "net/minecraft/world/level/block/state/BlockState",
                    "net/minecraft/world/level/Level",
                    "net/minecraft/core/BlockPos",
                    "net/minecraft/core/Direction",
                    "net/minecraft/world/entity/LivingEntity"
                }, 0, new Object[]{}));
                mn.instructions.insert(pre);
                changed = true;
            }
        }
        // useItemOn: return InteractionResult.SUCCESS after awardStat
        {
            MethodNode mn = getMethod(cn, "useItemOn",
                "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;Lnet/minecraft/world/phys/BlockHitResult;)Lnet/minecraft/world/InteractionResult;");
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m && m.name.equals("awardStat")) {
                    AbstractInsnNode nx = nextReal(n.getNext());
                    if (nx instanceof JumpInsnNode j && j.getOpcode() == Opcodes.GOTO) {
                        InsnList rep = new InsnList();
                        rep.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/InteractionResult",
                            "SUCCESS", "Lnet/minecraft/world/InteractionResult$Success;"));
                        rep.add(new InsnNode(Opcodes.ARETURN));
                        mn.instructions.insertBefore(j, rep);
                        mn.instructions.remove(j);
                        changed = true;
                    }
                    break;
                }
            }
        }
        return changed;
    }

    // 28. Stoneborn
    static boolean patchStoneborn(ClassNode cn) {
        boolean changed = false;
        // (a) addOffersFromItemListings attempt cap
        {
            MethodNode mn = getMethod(cn, "addOffersFromItemListings",
                "(Lnet/minecraft/world/level/storage/loot/LootContext;Lnet/minecraft/world/item/trading/MerchantOffers;Lnet/minecraft/core/HolderSet;I)V");
            boolean already = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m && m.owner.equals("java/lang/Math") && m.name.equals("max")) {
                    already = true;
                    break;
                }
            }
            if (!already) {
                // Find `iconst_0; istore 4` and following `iload 4; iload 3; if_icmpge L_exit`
                AbstractInsnNode istore4 = null;
                JumpInsnNode loopExit = null;
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ISTORE && v.var == 4 && istore4 == null) {
                        istore4 = n;
                    } else if (istore4 != null && n instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IF_ICMPGE) {
                        loopExit = j;
                        break;
                    }
                }
                require(istore4 != null && loopExit != null, "Stoneborn.addOffersFromItemListings anchors");
                // Before loop head (`iload 4`), init attempts(var 7)=0, maxAttempts(var 8)=Math.max(16, numberOfOffers*8)
                InsnList init = new InsnList();
                init.add(new InsnNode(Opcodes.ICONST_0));
                init.add(new VarInsnNode(Opcodes.ISTORE, 7));
                init.add(new IntInsnNode(Opcodes.BIPUSH, 16));
                init.add(new VarInsnNode(Opcodes.ILOAD, 3));
                init.add(new IntInsnNode(Opcodes.BIPUSH, 8));
                init.add(new InsnNode(Opcodes.IMUL));
                init.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
                init.add(new VarInsnNode(Opcodes.ISTORE, 8));
                mn.instructions.insert(istore4, init);

                // After loopExit: if (attempts++ >= maxAttempts) goto loopExit
                InsnList cap = new InsnList();
                cap.add(new VarInsnNode(Opcodes.ILOAD, 7));
                cap.add(new IincInsnNode(7, 1));
                cap.add(new VarInsnNode(Opcodes.ILOAD, 8));
                cap.add(new JumpInsnNode(Opcodes.IF_ICMPGE, loopExit.label));
                mn.instructions.insert(loopExit, cap);
                // Keep locals 7 & 8 (INTEGER, INTEGER) alive in every FrameNode inside the loop (from loopHead to before loopExit.label)
                for (AbstractInsnNode n = istore4.getNext(); n != null && n != loopExit.label; n = n.getNext()) {
                    if (n instanceof FrameNode fn && fn.local != null) {
                        List<Object> nl = new ArrayList<>(fn.local);
                        while (nl.size() < 7) nl.add(Opcodes.TOP);
                        if (nl.size() == 7) {
                            nl.add(Opcodes.INTEGER);
                            nl.add(Opcodes.INTEGER);
                        }
                        fn.local = nl;
                    }
                }
                changed = true;
            }
        }
        // (b) addAdditionalSaveData / readAdditionalSaveData persist MerchantOffers
        {
            MethodNode add = getMethod(cn, "addAdditionalSaveData", "(Lnet/minecraft/world/level/storage/ValueOutput;)V");
            boolean alreadyAdd = false;
            for (AbstractInsnNode n = add.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof LdcInsnNode l && "Offers".equals(l.cst)) { alreadyAdd = true; break; }
            }
            if (!alreadyAdd) {
                AbstractInsnNode ret = add.instructions.getLast();
                while (ret != null && ret.getOpcode() != Opcodes.RETURN) ret = ret.getPrevious();
                require(ret != null, "Stoneborn.addAdditionalSaveData RETURN");
                LabelNode lblSkip = new LabelNode();
                InsnList save = new InsnList();
                save.add(new VarInsnNode(Opcodes.ALOAD, 0));
                save.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "offers", "Lnet/minecraft/world/item/trading/MerchantOffers;"));
                save.add(new JumpInsnNode(Opcodes.IFNULL, lblSkip));
                save.add(new VarInsnNode(Opcodes.ALOAD, 0));
                save.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "offers", "Lnet/minecraft/world/item/trading/MerchantOffers;"));
                save.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/trading/MerchantOffers", "isEmpty", "()Z", false));
                save.add(new JumpInsnNode(Opcodes.IFNE, lblSkip));
                save.add(new VarInsnNode(Opcodes.ALOAD, 1));
                save.add(new LdcInsnNode("Offers"));
                save.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/trading/MerchantOffers",
                    "CODEC", "Lcom/mojang/serialization/Codec;"));
                save.add(new VarInsnNode(Opcodes.ALOAD, 0));
                save.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "offers", "Lnet/minecraft/world/item/trading/MerchantOffers;"));
                save.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/storage/ValueOutput",
                    "store", "(Ljava/lang/String;Lcom/mojang/serialization/Codec;Ljava/lang/Object;)V", true));
                save.add(lblSkip);
                save.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "net/minecraft/world/level/storage/ValueOutput"}, 0, new Object[]{}));
                add.instructions.insertBefore(ret, save);
                changed = true;
            }
            MethodNode read = getMethod(cn, "readAdditionalSaveData", "(Lnet/minecraft/world/level/storage/ValueInput;)V");
            boolean alreadyRead = false;
            for (AbstractInsnNode n = read.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof LdcInsnNode l && "Offers".equals(l.cst)) { alreadyRead = true; break; }
            }
            if (!alreadyRead) {
                AbstractInsnNode ret = read.instructions.getLast();
                while (ret != null && ret.getOpcode() != Opcodes.RETURN) ret = ret.getPrevious();
                require(ret != null, "Stoneborn.readAdditionalSaveData RETURN");
                InsnList load = new InsnList();
                load.add(new VarInsnNode(Opcodes.ALOAD, 0));
                load.add(new VarInsnNode(Opcodes.ALOAD, 1));
                load.add(new LdcInsnNode("Offers"));
                load.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/trading/MerchantOffers",
                    "CODEC", "Lcom/mojang/serialization/Codec;"));
                load.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/storage/ValueInput",
                    "read", "(Ljava/lang/String;Lcom/mojang/serialization/Codec;)Ljava/util/Optional;", true));
                load.add(new InsnNode(Opcodes.ACONST_NULL));
                load.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional",
                    "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
                load.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/trading/MerchantOffers"));
                load.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "offers", "Lnet/minecraft/world/item/trading/MerchantOffers;"));
                read.instructions.insertBefore(ret, load);
                changed = true;
            }
        }
        return changed;
    }

    // 29. Rotbelcher.handleEntityEvent: call super.handleEntityEvent(id)
    static boolean patchRotbelcher(ClassNode cn) {
        MethodNode mn = getMethod(cn, "handleEntityEvent", "(B)V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.getOpcode() == Opcodes.INVOKESPECIAL && m.name.equals("handleEntityEvent")) {
                return false;
            }
        }
        AbstractInsnNode ret = mn.instructions.getLast();
        while (ret != null && ret.getOpcode() != Opcodes.RETURN) ret = ret.getPrevious();
        require(ret != null, "Rotbelcher.handleEntityEvent RETURN");
        // if (id != 4 && id != 5) super.handleEntityEvent(id);
        LabelNode lblDone = new LabelNode();
        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ILOAD, 1));
        call.add(new InsnNode(Opcodes.ICONST_4));
        call.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lblDone));
        call.add(new VarInsnNode(Opcodes.ILOAD, 1));
        call.add(new InsnNode(Opcodes.ICONST_5));
        call.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lblDone));
        call.add(new VarInsnNode(Opcodes.ALOAD, 0));
        call.add(new VarInsnNode(Opcodes.ILOAD, 1));
        call.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.superName, "handleEntityEvent", "(B)V", false));
        call.add(lblDone);
        call.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, Opcodes.INTEGER}, 0, new Object[]{}));
        mn.instructions.insertBefore(ret, call);
        return true;
    }

    // 30. Rotbelcher$RotbelcherShootGoal.tick: projectile.getZ() -> this.rotbelcher.getZ()
    static boolean patchRotbelcherGoal(ClassNode cn) {
        MethodNode mn = getMethod(cn, "tick", "()V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.owner.equals("quek/undergarden/entity/projectile/RotbelcherProjectile")
                    && m.name.equals("getZ")) {
                AbstractInsnNode p = prevReal(n.getPrevious());
                require(p instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 13,
                    "RotbelcherShootGoal aload 13 before projectile.getZ()");
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                rep.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "rotbelcher",
                    "Lquek/undergarden/entity/monster/rotspawn/Rotbelcher;"));
                rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "quek/undergarden/entity/monster/rotspawn/Rotbelcher",
                    "getZ", "()D", false));
                mn.instructions.insertBefore(p, rep);
                mn.instructions.remove(p);
                mn.instructions.remove(n);
                return true;
            }
        }
        return false;
    }

    // 31. Forgotten.populateDefaultEquipmentSlots
    static boolean patchForgotten(ClassNode cn) {
        if (hasMethod(cn, "oalgo$v25_inDepletedMine",
                "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;)Z")) {
            MethodNode existing = getMethod(cn, "oalgo$v25_inDepletedMine",
                "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;)Z");
            MethodInsnNode isValidCall = null;
            for (AbstractInsnNode n = existing.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m
                        && m.owner.equals("net/minecraft/world/level/levelgen/structure/StructureStart")
                        && m.name.equals("isValid")
                        && m.desc.equals("()Z")) {
                    isValidCall = m;
                    break;
                }
            }
            if (isValidCall == null) return false;
            LabelNode lblRetFalse = null;
            for (AbstractInsnNode n = isValidCall.getNext(); n != null; n = n.getNext()) {
                if (n instanceof LabelNode ln) {
                    lblRetFalse = ln;
                    break;
                }
            }
            require(lblRetFalse != null, "Forgotten.oalgo$v25_inDepletedMine false label");
            InsnList repl = new InsnList();
            repl.add(new JumpInsnNode(Opcodes.IFNULL, lblRetFalse));
            repl.add(new InsnNode(Opcodes.ICONST_1));
            existing.instructions.insertBefore(isValidCall, repl);
            existing.instructions.remove(isValidCall);
            return true;
        }
        MethodNode mn = getMethod(cn, "populateDefaultEquipmentSlots",
            "(Lnet/minecraft/util/RandomSource;Lnet/minecraft/world/DifficultyInstance;)V");
        AbstractInsnNode start = null;
        JumpInsnNode branch = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 3) {
                AbstractInsnNode nx = nextReal(n.getNext());
                if (nx instanceof MethodInsnNode m && m.name.equals("structureManager")) {
                    start = n;
                }
            } else if (start != null && n instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFGT) {
                branch = j;
                break;
            }
        }
        require(start != null && branch != null, "Forgotten structureManager/IFGT anchors");
        LabelNode lblElse = branch.label;
        AbstractInsnNode after = branch.getNext();
        AbstractInsnNode cur = start;
        while (cur != null && cur != after) {
            AbstractInsnNode nx = cur.getNext();
            if (cur.getOpcode() >= 0) mn.instructions.remove(cur);
            cur = nx;
        }
        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 3));
        call.add(new VarInsnNode(Opcodes.ALOAD, 0));
        call.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "blockPosition", "()Lnet/minecraft/core/BlockPos;", false));
        call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$v25_inDepletedMine",
            "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;)Z", false));
        call.add(new JumpInsnNode(Opcodes.IFEQ, lblElse));
        mn.instructions.insertBefore(after, call);
        // Set local 4 to TOP in lblElse's FrameNode and all later frames where local 4 was Holder
        for (AbstractInsnNode n = lblElse.getNext(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn && fn.local != null && fn.local.size() > 4
                    && "net/minecraft/core/Holder".equals(fn.local.get(4))) {
                fn.local = new ArrayList<>(fn.local);
                fn.local.set(4, Opcodes.TOP);
            }
        }

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$v25_inDepletedMine",
            "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;)Z",
            null, null);
        LabelNode lblFalse = new LabelNode();
        InsnList hi = h.instructions;
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel",
            "structureManager", "()Lnet/minecraft/world/level/StructureManager;", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/StructureManager",
            "registryAccess", "()Lnet/minecraft/core/RegistryAccess;", false));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/Registries",
            "STRUCTURE", "Lnet/minecraft/resources/ResourceKey;"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/RegistryAccess",
            "lookup", "(Lnet/minecraft/resources/ResourceKey;)Ljava/util/Optional;", true));
        hi.add(new InsnNode(Opcodes.ACONST_NULL));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional",
            "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Registry"));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lblFalse));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, "quek/undergarden/registry/UGStructures",
            "DEPLETED_MINE", "Lnet/minecraft/resources/ResourceKey;"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Registry",
            "get", "(Lnet/minecraft/resources/ResourceKey;)Ljava/util/Optional;", true));
        hi.add(new InsnNode(Opcodes.ACONST_NULL));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional",
            "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Holder$Reference"));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lblFalse));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/Holder$Reference",
            "isBound", "()Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lblFalse));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/Holder$Reference",
            "value", "()Ljava/lang/Object;", false));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/levelgen/structure/Structure"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/StructureManager",
            "getStructureWithPieceAt", "(IIILnet/minecraft/world/level/levelgen/structure/Structure;)Lnet/minecraft/world/level/levelgen/structure/StructureStart;", false));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lblFalse));
        hi.add(new InsnNode(Opcodes.ICONST_1));
        hi.add(new InsnNode(Opcodes.IRETURN));
        hi.add(lblFalse);
        hi.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{
            "net/minecraft/server/level/ServerLevel",
            "net/minecraft/core/BlockPos"
        }, 0, new Object[]{}));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);
        return true;
    }

    // 32. UndergardenSpawnEvents.fixupSpawnHeight: mutablePos.getY() > level.getMinY()
    static boolean patchUndergardenSpawnEvents(ClassNode cn) {
        MethodNode mn = getMethod(cn, "fixupSpawnHeight",
            "(Lnet/minecraft/world/level/CollisionGetter;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/phys/Vec3;");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.name.equals("getY")) {
                AbstractInsnNode nx = nextReal(n.getNext());
                if (nx instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFGT) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/CollisionGetter",
                        "getMinY", "()I", true));
                    mn.instructions.insertBefore(j, rep);
                    j.setOpcode(Opcodes.IF_ICMPGT);
                    return true;
                }
                if (nx instanceof MethodInsnNode m2 && m2.name.equals("getMinY")) return false;
            }
        }
        return false;
    }

    // 33. CreateCritParticlePacket.lambda$handle$0: null-check mc.level
    static boolean patchCreateCritParticlePacket(ClassNode cn) {
        MethodNode mn = getMethod(cn, "lambda$handle$0", "(Lquek/undergarden/network/CreateCritParticlePacket;)V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && f.owner.equals("net/minecraft/client/Minecraft")
                    && f.name.equals("level")) {
                AbstractInsnNode nx = nextReal(n.getNext());
                if (nx instanceof JumpInsnNode || (nx instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE)) return false;
                LabelNode lblRet = new LabelNode();
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ASTORE, 2));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 2));
                rep.add(new JumpInsnNode(Opcodes.IFNULL, lblRet));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 2));
                mn.instructions.insert(n, rep);
                AbstractInsnNode ret = mn.instructions.getLast();
                while (ret != null && ret.getOpcode() != Opcodes.RETURN) ret = ret.getPrevious();
                mn.instructions.insert(ret, new InsnNode(Opcodes.RETURN));
                mn.instructions.insert(ret, new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
                mn.instructions.insert(ret, lblRet);
                return true;
            }
        }
        throw new IllegalStateException("Anchor failed: CreateCritParticlePacket.lambda$handle$0");
    }

    // 34. CloggrumBucketModel & GrongletRender: ConcurrentHashMap
    static boolean patchConcurrentMap(ClassNode cn, String targetField) {
        MethodNode clinit = getMethod(cn, "<clinit>", "()V");
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && f.getOpcode() == Opcodes.PUTSTATIC && f.name.equals(targetField)) {
                AbstractInsnNode prev = prevReal(n.getPrevious());
                if (prev instanceof MethodInsnNode m && m.owner.equals("java/util/concurrent/ConcurrentHashMap")) {
                    return false;
                }
                if (prev instanceof MethodInsnNode m && m.owner.equals("com/google/common/collect/Maps") && m.name.equals("newHashMap")) {
                    InsnList rep = new InsnList();
                    rep.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ConcurrentHashMap"));
                    rep.add(new InsnNode(Opcodes.DUP));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false));
                    clinit.instructions.insertBefore(prev, rep);
                    clinit.instructions.remove(prev);
                    return true;
                }
                if (prev instanceof MethodInsnNode m && m.owner.equals("java/util/HashMap") && m.name.equals("<init>")) {
                    AbstractInsnNode dup = prevReal(prev.getPrevious());
                    AbstractInsnNode nw = prevReal(dup.getPrevious());
                    require(nw instanceof TypeInsnNode t && t.getOpcode() == Opcodes.NEW && t.desc.equals("java/util/HashMap"),
                        cn.name + " new HashMap");
                    ((TypeInsnNode) nw).desc = "java/util/concurrent/ConcurrentHashMap";
                    m.owner = "java/util/concurrent/ConcurrentHashMap";
                    return true;
                }
            }
        }
        throw new IllegalStateException("Anchor failed: " + cn.name + "." + targetField);
    }

    // 35. SlingshotProjectile.{onHitBlock,handleEntityEvent}
    static boolean patchSlingshotProjectile(ClassNode cn) {
        boolean changed = false;
        {
            MethodNode mn = getMethod(cn, "onHitBlock", "(Lnet/minecraft/world/phys/BlockHitResult;)V");
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode f && f.getOpcode() == Opcodes.GETFIELD && f.name.equals("ricochetTimes")) {
                    AbstractInsnNode nx = nextReal(n.getNext());
                    if (nx instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNE) {
                        j.setOpcode(Opcodes.IFGT);
                        changed = true;
                        break;
                    }
                    if (nx instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFGT) break;
                }
            }
        }
        {
            MethodNode mn = getMethod(cn, "handleEntityEvent", "(B)V");
            boolean already = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNULL) {
                    already = true;
                    break;
                }
            }
            if (!already) {
                AbstractInsnNode store2 = null;
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE && v.var == 2) {
                        store2 = n;
                        break;
                    }
                }
                require(store2 != null, "SlingshotProjectile.handleEntityEvent astore 2");
                AbstractInsnNode ret = mn.instructions.getLast();
                while (ret != null && ret.getOpcode() != Opcodes.RETURN) ret = ret.getPrevious();
                LabelNode lblRet = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
                guard.add(new JumpInsnNode(Opcodes.IFNULL, lblRet));
                mn.instructions.insert(store2, guard);
                mn.instructions.insertBefore(ret, lblRet);
                changed = true;
            }
        }
        return changed;
    }

    // 36. SlingshotItem.getMaxDamage
    static boolean patchSlingshotItem(ClassNode cn) {
        if (hasMethod(cn, "oalgo$v25_longevity", "(Lnet/minecraft/world/item/ItemStack;)I")) {
            return false;
        }
        MethodNode mn = getMethod(cn, "getMaxDamage", "(Lnet/minecraft/world/item/ItemStack;)I");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        LabelNode lblRet = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/item/ProjectileWeaponItem",
            "getMaxDamage", "(Lnet/minecraft/world/item/ItemStack;)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$v25_longevity",
            "(Lnet/minecraft/world/item/ItemStack;)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFLE, lblRet));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lblRet);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, "net/minecraft/world/item/ItemStack", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.IRETURN));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$v25_longevity", "(Lnet/minecraft/world/item/ItemStack;)I", null, null);
        LabelNode lblZero = new LabelNode();
        InsnList hi = h.instructions;
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "quek/undergarden/Undergarden",
            "registryAccessStatic", "()Lnet/minecraft/core/RegistryAccess;", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 1));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lblZero));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/Registries",
            "ENCHANTMENT", "Lnet/minecraft/resources/ResourceKey;"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/RegistryAccess",
            "lookup", "(Lnet/minecraft/resources/ResourceKey;)Ljava/util/Optional;", true));
        hi.add(new InsnNode(Opcodes.ACONST_NULL));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional",
            "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Registry"));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lblZero));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, "quek/undergarden/registry/UGEnchantments",
            "LONGEVITY", "Lnet/minecraft/resources/ResourceKey;"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Registry",
            "get", "(Lnet/minecraft/resources/ResourceKey;)Ljava/util/Optional;", true));
        hi.add(new InsnNode(Opcodes.ACONST_NULL));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional",
            "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Holder$Reference"));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lblZero));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack",
            "getEnchantmentLevel", "(Lnet/minecraft/core/Holder;)I", false));
        hi.add(new InsnNode(Opcodes.IRETURN));
        hi.add(lblZero);
        hi.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/world/item/ItemStack"}, 0, new Object[]{}));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);
        return true;
    }

    // 37. ShardTorchBlock.drawParticlesTo
    static boolean patchShardTorchBlock(ClassNode cn) {
        if (hasMethod(cn, "oalgo$v25_trailFactor", "(II)D")) return false;
        MethodNode mn = getMethod(cn, "drawParticlesTo",
            "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/phys/Vec3;Lnet/minecraft/world/entity/Entity;)V");
        AbstractInsnNode ddiv = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.DDIV) { ddiv = n; break; }
        }
        require(ddiv != null, "ShardTorchBlock.drawParticlesTo DDIV");
        AbstractInsnNode start = ddiv;
        while (start != null && !(start instanceof VarInsnNode v && v.getOpcode() == Opcodes.ILOAD && v.var == 4)) {
            start = prevReal(start.getPrevious());
        }
        require(start != null, "ShardTorchBlock iload 4");
        AbstractInsnNode after = ddiv.getNext();
        AbstractInsnNode cur = start;
        while (cur != null && cur != after) {
            AbstractInsnNode nx = cur.getNext();
            if (cur.getOpcode() >= 0) mn.instructions.remove(cur);
            cur = nx;
        }
        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ILOAD, 4));
        call.add(new VarInsnNode(Opcodes.ILOAD, 3));
        call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$v25_trailFactor", "(II)D", false));
        mn.instructions.insertBefore(after, call);

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$v25_trailFactor", "(II)D", null, null);
        LabelNode lblDiv = new LabelNode();
        InsnList hi = h.instructions;
        hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hi.add(new InsnNode(Opcodes.ICONST_1));
        hi.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lblDiv));
        hi.add(new InsnNode(Opcodes.DCONST_0));
        hi.add(new InsnNode(Opcodes.DRETURN));
        hi.add(lblDiv);
        hi.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 0));
        hi.add(new InsnNode(Opcodes.I2D));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hi.add(new InsnNode(Opcodes.I2D));
        hi.add(new InsnNode(Opcodes.DCONST_1));
        hi.add(new InsnNode(Opcodes.DSUB));
        hi.add(new InsnNode(Opcodes.DDIV));
        hi.add(new InsnNode(Opcodes.DRETURN));
        cn.methods.add(h);
        return true;
    }

    // 38. TotemBeamParticle.tick
    static boolean patchTotemBeamParticle(ClassNode cn) {
        if (hasMethod(cn, "oalgo$v25_invRemaining", "(I)D")) return false;
        MethodNode mn = getMethod(cn, "tick", "()V");
        AbstractInsnNode ddiv = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.DDIV) { ddiv = n; break; }
        }
        require(ddiv != null, "TotemBeamParticle.tick DDIV");
        AbstractInsnNode i2d = prevReal(ddiv.getPrevious());
        AbstractInsnNode il1 = prevReal(i2d.getPrevious());
        AbstractInsnNode d1 = prevReal(il1.getPrevious());
        require(d1.getOpcode() == Opcodes.DCONST_1 && il1 instanceof VarInsnNode v && v.var == 1,
            "TotemBeamParticle dconst_1 iload 1 i2d ddiv");
        mn.instructions.insertBefore(d1, new VarInsnNode(Opcodes.ILOAD, 1));
        mn.instructions.insertBefore(d1, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
            "oalgo$v25_invRemaining", "(I)D", false));
        mn.instructions.remove(d1);
        mn.instructions.remove(il1);
        mn.instructions.remove(i2d);
        mn.instructions.remove(ddiv);

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$v25_invRemaining", "(I)D", null, null);
        LabelNode lblPos = new LabelNode();
        InsnList hi = h.instructions;
        hi.add(new VarInsnNode(Opcodes.ILOAD, 0));
        hi.add(new JumpInsnNode(Opcodes.IFGT, lblPos));
        hi.add(new InsnNode(Opcodes.DCONST_1));
        hi.add(new InsnNode(Opcodes.DRETURN));
        hi.add(lblPos);
        hi.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{Opcodes.INTEGER}, 0, new Object[]{}));
        hi.add(new InsnNode(Opcodes.DCONST_1));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 0));
        hi.add(new InsnNode(Opcodes.I2D));
        hi.add(new InsnNode(Opcodes.DDIV));
        hi.add(new InsnNode(Opcodes.DRETURN));
        cn.methods.add(h);
        return true;
    }

    // 39. UGClientRegistrationEvents.lambda$registerItemDecorations$1
    static boolean patchUGClientRegEvents(ClassNode cn) {
        MethodNode mn = getMethod(cn, "lambda$registerItemDecorations$1",
            "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;Lnet/minecraft/client/gui/Font;Lnet/minecraft/world/item/ItemStack;II)V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ILOAD && v.var == 5) {
                AbstractInsnNode nx = nextReal(n.getNext());
                if (nx instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFLE) {
                    AbstractInsnNode nx2 = nextReal(j.getNext());
                    if (nx2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ILOAD && v2.var == 6) {
                        return false;
                    }
                    InsnList guard = new InsnList();
                    guard.add(new VarInsnNode(Opcodes.ILOAD, 6));
                    guard.add(new JumpInsnNode(Opcodes.IFLE, j.label));
                    mn.instructions.insert(j, guard);
                    return true;
                }
            }
        }
        throw new IllegalStateException("Anchor failed: UGClientRegistrationEvents.lambda$registerItemDecorations$1");
    }

    static byte[] patchClass(String name, byte[] bytes, int[] count) {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        boolean c = switch (name) {
            case "quek/undergarden/block/CarvedGloomgourdBlock.class" -> patchCarvedGloomgourd(cn);
            case "quek/undergarden/block/entity/DepthrockPotBlockEntity.class" -> patchDepthrockPotBE(cn);
            case "quek/undergarden/component/UndergardenData.class" -> patchUndergardenData(cn);
            case "quek/undergarden/item/bucket/UGBucketItem.class" -> patchUGBucketItem(cn);
            case "quek/undergarden/entity/projectile/slingshot/effect/entity/AddMobEffectHitEffect.class" -> patchAddMobEffectHitEffect(cn);
            case "quek/undergarden/block/entity/InfuserBlockEntity.class" -> patchInfuserBE(cn);
            case "quek/undergarden/event/UthericInfectionEvents.class" -> patchUthericInfectionEvents(cn);
            case "quek/undergarden/effect/PurityEffect.class" -> patchPurityEffect(cn);
            case "quek/undergarden/event/UndergardenCommonEvents.class" -> patchUndergardenCommonEvents(cn);
            case "quek/undergarden/client/render/item/CloggrumShieldSpecialRenderer.class" -> patchCloggrumShield(cn);
            case "quek/undergarden/world/gen/trunkplacer/SmogstemTrunkPlacer.class" -> patchSmogstemTrunkPlacer(cn);
            case "quek/undergarden/world/gen/feature/AncientRootFeature.class" -> patchAncientRootFeature(cn);
            case "quek/undergarden/world/gen/feature/SmogVentFeature.class" -> patchSmogVentFeature(cn);
            case "quek/undergarden/block/SmogVentBlock.class" -> patchSmogVentBlock(cn);
            case "quek/undergarden/block/ThornreedBlock.class" -> patchThornreedBlock(cn);
            case "quek/undergarden/block/SpreadingDeepturfBlock.class" -> patchSpreadingDeepturfBlock(cn);
            case "quek/undergarden/world/gen/feature/UtheriumCrystalFeature$LargeCrystal.class" -> patchUtheriumCrystal(cn);
            case "quek/undergarden/entity/monster/cavern/Muncher.class" -> patchMuncher(cn);
            case "quek/undergarden/entity/monster/boss/ForgottenGuardian.class" -> patchForgottenGuardian(cn);
            case "quek/undergarden/entity/animal/dweller/Dweller.class" -> patchDwellerClean(cn);
            case "quek/undergarden/entity/Boomgourd.class" -> patchBoomgourd(cn);
            case "quek/undergarden/block/BoomgourdBlock.class" -> patchBoomgourdBlock(cn);
            case "quek/undergarden/entity/monster/stoneborn/Stoneborn.class" -> patchStoneborn(cn);
            case "quek/undergarden/entity/monster/rotspawn/Rotbelcher.class" -> patchRotbelcher(cn);
            case "quek/undergarden/entity/monster/rotspawn/Rotbelcher$RotbelcherShootGoal.class" -> patchRotbelcherGoal(cn);
            case "quek/undergarden/entity/monster/Forgotten.class" -> patchForgotten(cn);
            case "quek/undergarden/event/UndergardenSpawnEvents.class" -> patchUndergardenSpawnEvents(cn);
            case "quek/undergarden/network/CreateCritParticlePacket.class" -> patchCreateCritParticlePacket(cn);
            case "quek/undergarden/client/model/item/CloggrumBucketModel.class" -> patchConcurrentMap(cn, "TEXTURE_MAP");
            case "quek/undergarden/client/render/blockentity/GrongletRender.class" -> patchConcurrentMap(cn, "TEXTURE_CACHE");
            case "quek/undergarden/entity/projectile/slingshot/SlingshotProjectile.class" -> patchSlingshotProjectile(cn);
            case "quek/undergarden/item/tool/SlingshotItem.class" -> patchSlingshotItem(cn);
            case "quek/undergarden/block/ShardTorchBlock.class" -> patchShardTorchBlock(cn);
            case "quek/undergarden/client/particle/TotemBeamParticle.class" -> patchTotemBeamParticle(cn);
            case "quek/undergarden/client/event/UGClientRegistrationEvents.class" -> patchUGClientRegEvents(cn);
            default -> false;
        };
        if (!c) return null;
        count[0]++;
        return writeAndVerify(cn);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        List<String> targets = List.of(
            "quek/undergarden/block/CarvedGloomgourdBlock.class",
            "quek/undergarden/block/entity/DepthrockPotBlockEntity.class",
            "quek/undergarden/component/UndergardenData.class",
            "quek/undergarden/item/bucket/UGBucketItem.class",
            "quek/undergarden/entity/projectile/slingshot/effect/entity/AddMobEffectHitEffect.class",
            "quek/undergarden/block/entity/InfuserBlockEntity.class",
            "quek/undergarden/event/UthericInfectionEvents.class",
            "quek/undergarden/effect/PurityEffect.class",
            "quek/undergarden/event/UndergardenCommonEvents.class",
            "quek/undergarden/client/render/item/CloggrumShieldSpecialRenderer.class",
            "quek/undergarden/world/gen/trunkplacer/SmogstemTrunkPlacer.class",
            "quek/undergarden/world/gen/feature/AncientRootFeature.class",
            "quek/undergarden/world/gen/feature/SmogVentFeature.class",
            "quek/undergarden/block/SmogVentBlock.class",
            "quek/undergarden/block/ThornreedBlock.class",
            "quek/undergarden/block/SpreadingDeepturfBlock.class",
            "quek/undergarden/world/gen/feature/UtheriumCrystalFeature$LargeCrystal.class",
            "quek/undergarden/entity/monster/cavern/Muncher.class",
            "quek/undergarden/entity/monster/boss/ForgottenGuardian.class",
            "quek/undergarden/entity/animal/dweller/Dweller.class",
            "quek/undergarden/entity/Boomgourd.class",
            "quek/undergarden/block/BoomgourdBlock.class",
            "quek/undergarden/entity/monster/stoneborn/Stoneborn.class",
            "quek/undergarden/entity/monster/rotspawn/Rotbelcher.class",
            "quek/undergarden/entity/monster/rotspawn/Rotbelcher$RotbelcherShootGoal.class",
            "quek/undergarden/entity/monster/Forgotten.class",
            "quek/undergarden/event/UndergardenSpawnEvents.class",
            "quek/undergarden/network/CreateCritParticlePacket.class",
            "quek/undergarden/client/model/item/CloggrumBucketModel.class",
            "quek/undergarden/client/render/blockentity/GrongletRender.class",
            "quek/undergarden/entity/projectile/slingshot/SlingshotProjectile.class",
            "quek/undergarden/item/tool/SlingshotItem.class",
            "quek/undergarden/block/ShardTorchBlock.class",
            "quek/undergarden/client/particle/TotemBeamParticle.class",
            "quek/undergarden/client/event/UGClientRegistrationEvents.class"
        );
        int[] count = new int[1];
        List<String> changedNames = new ArrayList<>();
        for (String name : targets) {
            Path p = inDir.resolve(name);
            if (!Files.exists(p)) {
                throw new IllegalStateException("Missing extracted class: " + name);
            }
            byte[] patched = patchClass(name, Files.readAllBytes(p), count);
            if (patched != null) {
                changedNames.add(name);
                if (mode.equals("apply")) {
                    Path out = outDir.resolve(name);
                    Files.createDirectories(out.getParent());
                    Files.write(out, patched);
                }
            }
        }
        System.out.println("MODE=" + mode + " CHANGED=" + count[0] + " FILES=" + changedNames);
        if (mode.equals("check")) {
            System.exit(count[0] == 0 ? 0 : 1);
        }
    }
}
"""

TARGET_CLASSES = (
    "quek/undergarden/block/CarvedGloomgourdBlock.class",
    "quek/undergarden/block/entity/DepthrockPotBlockEntity.class",
    "quek/undergarden/component/UndergardenData.class",
    "quek/undergarden/item/bucket/UGBucketItem.class",
    "quek/undergarden/entity/projectile/slingshot/effect/entity/AddMobEffectHitEffect.class",
    "quek/undergarden/block/entity/InfuserBlockEntity.class",
    "quek/undergarden/event/UthericInfectionEvents.class",
    "quek/undergarden/effect/PurityEffect.class",
    "quek/undergarden/event/UndergardenCommonEvents.class",
    "quek/undergarden/client/render/item/CloggrumShieldSpecialRenderer.class",
    "quek/undergarden/world/gen/trunkplacer/SmogstemTrunkPlacer.class",
    "quek/undergarden/world/gen/feature/AncientRootFeature.class",
    "quek/undergarden/world/gen/feature/SmogVentFeature.class",
    "quek/undergarden/block/SmogVentBlock.class",
    "quek/undergarden/block/ThornreedBlock.class",
    "quek/undergarden/block/SpreadingDeepturfBlock.class",
    "quek/undergarden/world/gen/feature/UtheriumCrystalFeature$LargeCrystal.class",
    "quek/undergarden/entity/monster/cavern/Muncher.class",
    "quek/undergarden/entity/monster/boss/ForgottenGuardian.class",
    "quek/undergarden/entity/animal/dweller/Dweller.class",
    "quek/undergarden/entity/Boomgourd.class",
    "quek/undergarden/block/BoomgourdBlock.class",
    "quek/undergarden/entity/monster/stoneborn/Stoneborn.class",
    "quek/undergarden/entity/monster/rotspawn/Rotbelcher.class",
    "quek/undergarden/entity/monster/rotspawn/Rotbelcher$RotbelcherShootGoal.class",
    "quek/undergarden/entity/monster/Forgotten.class",
    "quek/undergarden/event/UndergardenSpawnEvents.class",
    "quek/undergarden/network/CreateCritParticlePacket.class",
    "quek/undergarden/client/model/item/CloggrumBucketModel.class",
    "quek/undergarden/client/render/blockentity/GrongletRender.class",
    "quek/undergarden/entity/projectile/slingshot/SlingshotProjectile.class",
    "quek/undergarden/item/tool/SlingshotItem.class",
    "quek/undergarden/block/ShardTorchBlock.class",
    "quek/undergarden/client/particle/TotemBeamParticle.class",
    "quek/undergarden/client/event/UGClientRegistrationEvents.class",
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def asm_classpath(asm_dir: Path) -> str:
    jars = sorted(str(p) for p in asm_dir.rglob("*.jar"))
    if not jars:
        raise RuntimeError(f"No ASM jars found under {asm_dir}")
    return os.pathsep.join(jars)


def compile_helper(tmp: Path, asm_dir: Path, jdk_bin: Path) -> str:
    src = tmp / "PatchUndergardenV25.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    cp = asm_classpath(asm_dir)
    javac = str(jdk_bin / ("javac.exe" if os.name == "nt" else "javac"))
    proc = subprocess.run([javac, "-cp", cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return cp + os.pathsep + str(tmp)


def check_jar_integrity(jar_path: Path) -> tuple[str | None, int, list[str]]:
    bad_jij: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as z:
        tz = z.testzip()
        names = z.namelist()
        dups = len(names) - len(set(names))
        for n in names:
            if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                data = z.read(n)
                try:
                    with zipfile.ZipFile(tmp_bytes := __import__("io").BytesIO(data), "r") as jz:
                        if jz.testzip() is not None:
                            bad_jij.append(n)
                except Exception:
                    bad_jij.append(n)
    return tz, dups, bad_jij


def run_patch(jar_path: Path, mode: str, asm_dir: Path, jdk_bin: Path) -> int:
    java = str(jdk_bin / ("java.exe" if os.name == "nt" else "java"))
    with tempfile.TemporaryDirectory(prefix="ug_v25_") as td:
        tmp = Path(td)
        in_dir = tmp / "in"
        out_dir = tmp / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        cp = compile_helper(tmp, asm_dir, jdk_bin)
        with zipfile.ZipFile(jar_path, "r") as zin:
            names = set(zin.namelist())
            for tc in TARGET_CLASSES:
                if tc not in names:
                    raise RuntimeError(f"Missing target class in JAR: {tc}")
                dest = in_dir / tc
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zin.read(tc))
        proc = subprocess.run(
            [java, "-cp", cp, "PatchUndergardenV25", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        print(proc.stdout.strip())
        if proc.stderr.strip():
            print(proc.stderr.strip(), file=sys.stderr)
        if mode == "check":
            return proc.returncode
        if proc.returncode != 0:
            raise RuntimeError(f"Java patcher failed rc={proc.returncode}")

        replacements: dict[str, bytes] = {}
        for p in out_dir.rglob("*.class"):
            rel = p.relative_to(out_dir).as_posix()
            replacements[rel] = p.read_bytes()
        if not replacements:
            print("No changes needed (already patched).")
            return 0

        out_jar = tmp / "patched.jar"
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            out_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                if info.filename in seen:
                    continue
                seen.add(info.filename)
                zi = zipfile.ZipInfo(info.filename, date_time=DETERMINISTIC_ZIP_DATE)
                zi.compress_type = info.compress_type
                zi.external_attr = info.external_attr
                if info.filename in replacements:
                    zout.writestr(zi, replacements[info.filename])
                else:
                    zout.writestr(zi, zin.read(info.filename))
        os.replace(out_jar, jar_path)
        return 0


def self_test(jar_path: Path, asm_dir: Path, jdk_bin: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="ug_v25_st_") as td:
        tmp = Path(td)
        a = tmp / "a.jar"
        b = tmp / "b.jar"
        c = tmp / "c.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)

        neg_before = run_patch(a, "check", asm_dir, jdk_bin)
        run_patch(a, "apply", asm_dir, jdk_bin)
        sha_a1 = sha256_file(a)
        check_after = run_patch(a, "check", asm_dir, jdk_bin)

        shutil.copy2(a, c)
        run_patch(c, "apply", asm_dir, jdk_bin)
        sha_c = sha256_file(c)

        run_patch(b, "apply", asm_dir, jdk_bin)
        sha_b = sha256_file(b)

        tz, dups, bad_jij = check_jar_integrity(a)
        idem = (sha_a1 == sha_c) and (check_after == 0)
        det = (sha_a1 == sha_b)
        neg = (neg_before != 0)
        print(
            f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip={tz} dups={dups} bad_jij={bad_jij} "
            f"sha={sha_a1}"
        )
        return 0 if (idem and det and neg and tz is None and dups == 0 and not bad_jij) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("target", nargs="?", default=str(DEFAULT_TARGET_JAR))
    ap.add_argument("--jar", default=None)
    ap.add_argument("--asm-dir", default=str(DEFAULT_ASM_DIR))
    ap.add_argument("--jdk-bin", default=str(DEFAULT_JDK_BIN))
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    jar_path = Path(args.jar if args.jar else args.target)
    if jar_path.is_dir():
        jar_path = jar_path / DEFAULT_TARGET_JAR.name
    asm_dir = Path(args.asm_dir)
    jdk_bin = Path(args.jdk_bin)

    if args.self_test:
        return self_test(jar_path, asm_dir, jdk_bin)
    if args.check:
        return run_patch(jar_path, "check", asm_dir, jdk_bin)
    return run_patch(jar_path, "apply", asm_dir, jdk_bin)


if __name__ == "__main__":
    raise SystemExit(main())
